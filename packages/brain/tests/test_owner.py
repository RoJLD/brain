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


def test_a_command_that_prints_any_document_refuses_the_owners_files(brain, capsys):
    """brain spec show, and so the tool brain_spec_show: a path, a Doc id, a link, another case, a node's anchor."""
    (brain / "docs").mkdir()
    (brain / "docs" / "tea.md").write_text("# Tea\n", encoding="utf-8")
    _section(brain, "health", "v: 1\nsection: health\nlines: [{text: a private matter}]\n")
    (brain / "notes" / "graph" / "nodes").mkdir()
    (brain / "notes" / "graph" / "nodes" / "work.yaml").write_text(
        '- {id: spec-odd, type: Spec, status: active, title: S, anchor: "notes/owner/dossier/health.yaml"}\n',
        encoding="utf-8")
    refs = [f"{at}{f}" for f in (owner.CARD, f"{owner.DOSSIER}/health.yaml", f"{owner.DOSSIER}/home.yaml")
            for at in ("", "doc:brain:", f"{brain.as_posix()}/")]
    if os.name != "nt":
        (brain / "docs" / "linked.md").symlink_to(brain / owner.DOSSIER / "health.yaml")
        refs.append("docs/linked.md")
    for ref in (*refs, "spec-odd"):
        for more in ((), ("--toc",), ("--json",)):
            code = cli.main(["--root", str(brain), "spec", "show", ref, *more])
            out, err = capsys.readouterr()
            assert (code, out) == (1, "") and "brain owner show" in err and "private matter" not in err, ref
    assert owner.named("Notes/Owner/Dossier/health.yaml") and owner.named("notes\\owner\\card.yaml")   # Windows, macOS
    assert cli.main(["--root", str(brain), "spec", "show", "docs/tea.md"]) == 0


@pytest.mark.skipif(os.name == "nt", reason="needs a symbolic link")
@pytest.mark.parametrize("linked", [owner.FOLDER, owner.DOSSIER, f"{owner.DOSSIER}/home.yaml", owner.CARD])
def test_the_owners_files_kept_elsewhere_by_a_link_are_refused_too(brain, capsys, linked):
    """The card, the dossier, its folder or one section is a link to another place of the repo."""
    (brain / linked).rename(brain / "kept")
    (brain / linked).symlink_to(brain / "kept")
    name = owner.CARD if linked == owner.CARD else f"{owner.DOSSIER}/home.yaml"
    real = (brain / name).resolve().relative_to(brain.resolve()).as_posix()
    for ref in (name, f"doc:brain:{name}", real, f"doc:brain:{real}"):
        code = cli.main(["--root", str(brain), "spec", "show", ref])
        out, err = capsys.readouterr()
        assert (code, out) == (1, "") and "brain owner show" in err, ref


def _shown(brain, capsys, ref) -> str:
    code = cli.main(["--root", str(brain), "spec", "show", str(ref)])
    out, err = capsys.readouterr()
    return "refused" if (code, out) == (1, "") and "brain owner show" in err else out


def test_every_file_of_the_dossiers_folder_is_refused_sealed_or_not_and_the_card(brain, capsys):
    (brain / owner.DOSSIER / "old").mkdir()
    for name in ("dossier/health.yaml.age", "dossier/README.md", "dossier/old/home.yaml", "card.yaml.age"):
        (brain / owner.FOLDER / name).write_text("a private matter\n", encoding="utf-8")
        assert _shown(brain, capsys, f"{owner.FOLDER}/{name}") == "refused", name
    (brain / owner.FOLDER / "design.md").write_text("# Tea\n", encoding="utf-8")
    assert "# Tea" in _shown(brain, capsys, f"{owner.FOLDER}/design.md")


@pytest.mark.skipif(os.name == "nt", reason="needs a symbolic link")
def test_a_folder_the_dossier_links_to_is_refused_by_both_its_names(brain, capsys):   # and a loop hides nothing
    (brain / "kept").mkdir()
    (brain / "kept" / "old.yaml").write_text("a private matter\n", encoding="utf-8")
    (brain / owner.DOSSIER / "archive").symlink_to("../../../kept")
    (brain / owner.DOSSIER / "loop.yaml").symlink_to("loop.yaml")
    (brain / "tea.md").write_text("# Tea\n", encoding="utf-8")
    for ref in (f"{owner.DOSSIER}/archive/old.yaml", f"doc:brain:{owner.DOSSIER}/archive/old.yaml", "kept/old.yaml",
                brain / "kept" / "old.yaml"):
        assert _shown(brain, capsys, ref) == "refused", ref
    assert "# Tea" in _shown(brain, capsys, "tea.md")


@pytest.mark.skipif(os.name == "nt", reason="needs a symbolic link")
def test_a_link_inside_a_linked_folder_is_refused_and_a_link_to_the_root_is_no_folder_of_the_dossier(brain, capsys):
    for folder in ("kept", "far", "kept/sub"):
        (brain / folder).mkdir()
    (brain / "far" / "c.yaml").write_text("a private matter\n", encoding="utf-8")
    (brain / "far" / "tea.md").write_text("# Tea\n", encoding="utf-8")
    (brain / "kept" / "c.yaml").symlink_to("../far/c.yaml")
    (brain / "kept" / "sub" / "back").symlink_to("..")   # a loop
    (brain / owner.DOSSIER / "archive").symlink_to(brain / "kept")
    (brain / owner.DOSSIER / "all").symlink_to(brain)
    for ref in ("kept/c.yaml", "far/c.yaml", f"{owner.DOSSIER}/archive/c.yaml"):
        assert _shown(brain, capsys, ref) == "refused", ref
    assert "# Tea" in _shown(brain, capsys, "far/tea.md")


@pytest.mark.skipif(os.name == "nt", reason="needs a symbolic link")
def test_where_every_inode_is_0_the_files_are_told_by_their_real_names(brain, capsys, monkeypatch):
    (brain / "kept").mkdir()
    (brain / "kept" / "old.yaml").write_text("a private matter\n", encoding="utf-8")
    (brain / owner.DOSSIER / "archive").symlink_to(brain / "kept")
    (brain / "tea.md").write_text("# Tea\n", encoding="utf-8")
    real = os.stat

    def stat(path, *a, **kw):
        st = real(path, *a, **kw)
        return os.stat_result((st.st_mode, 0, *st[2:]))
    with monkeypatch.context() as patched:
        patched.setattr(owner.os, "stat", stat)
        kept, tea = owner.holds(brain / "kept" / "old.yaml", brain), owner.holds(brain / "tea.md", brain)
    assert kept and not tea


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs a user file modes stop")
@pytest.mark.parametrize("mode", [0, 0o111])
def test_a_dossier_this_user_may_not_list_hides_no_other_document(brain, capsys, mode):
    (brain / "tea.md").write_text("# Tea\n", encoding="utf-8")
    (brain / owner.DOSSIER).chmod(mode)
    try:
        assert "# Tea" in _shown(brain, capsys, "tea.md")
        assert _shown(brain, capsys, f"{owner.DOSSIER}/home.yaml") == "refused"
    finally:
        (brain / owner.DOSSIER).chmod(0o755)


def test_check_tells_the_cards_warnings_in_full(brain, capsys, monkeypatch):
    monkeypatch.setenv("BRAIN_STRICT", "0")
    _card(brain, "seasons: [spring]\npriority: {now: x, set: 2025-12-31}\n")
    said = json.loads(_run(brain, capsys, "check", "--json")[1])["warnings"]
    assert any("unknown field 'seasons'" in w for w in said) and any("set 15 days ago" in w for w in said)


def _section(root, sid: str, text: str, name: str = "") -> owner.Entry:
    (root / owner.DOSSIER / (name or f"{sid}.yaml")).write_text(text, encoding="utf-8")
    return next(e for e in owner.check_dossier(root) if e.id == sid)


def _run(root, capsys, *argv) -> tuple[int, str, str]:
    code = cli.main(["--root", str(root), "owner", *argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def _said(root, capsys, sid: str, *reach) -> str:
    """All that show, show --section and check print, on stdout and stderr, in text and in JSON; at ``personal`` unless
    said otherwise, the one reach that reads the dossier."""
    reach = reach or ("--reach", "personal")
    return "".join("".join(_run(root, capsys, *argv)[1:]) for args in (
        ("show", *reach), ("show", "--section", sid, *reach), ("check",)) for argv in (args, (*args, "--json")))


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
    assert doc["dossier"] == {"reach": "personal"} and tuple(doc["dossier"]) == owner.KEYS["dossier"]
    assert cli.main(["owner", "sections"]) == 0
    out = capsys.readouterr().out
    assert "leisure        private       -" in out and "the dossier's reach: personal" in out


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
    assert "dossier: not received at reach own (its reach: personal)" in out and "home" not in out


def test_a_key_this_engine_does_not_know_is_kept_and_shown_at_the_narrowest_reach_only(brain, monkeypatch):
    monkeypatch.setenv("BRAIN_STRICT", "0")
    shutil.copyfile(CARD / "newer.yaml", brain / owner.CARD)
    card = owner.read_card(brain)
    assert card.errors == [] and len(card.warnings) == 2 and card.unknown == {"level.mentors", "seasons"}
    for reach in ("everywhere", "own"):   # level reaches every session: a newer key inside it does not follow
        got, left = owner.received(card, reach)
        assert "mentors" not in got["level"] and "seasons" not in got and "seasons" not in left   # nor is it named
    assert owner.received(card, "personal") == (card.data, [])
    with pytest.raises(ValueError, match="one of everywhere, own, personal"):
        owner.received(card, "team")


@pytest.mark.parametrize("argv, reach", [((), "own"), (("--reach", "own"), "own"),
                                         (("--reach", "everywhere"), "everywhere")])
@pytest.mark.parametrize("sid", ["home", "health", "garden"])
def test_the_dossier_is_received_by_the_personal_spheres_sessions_only(brain, capsys, sid, argv, reach):
    """OWN-6: a session of the owner's other projects, the default, learns no more of it than an employer's."""
    _section(brain, "health", "v: 1\nsection: health\nhome: elsewhere\nlines: [{text: x}]\n")
    code, out, err = _run(brain, capsys, "show", *argv, "--json")
    assert (code, err) == (0, "") and json.loads(out)["dossier"] is None
    code, out, err = _run(brain, capsys, "show", *argv)
    assert (code, err) == (0, "") and f"dossier: not received at reach {reach} (its reach: personal)" in out
    assert not [w for w in ("health", "home", "kiln shed") if w in out]
    code, out, err = _run(brain, capsys, "show", *argv, "--section", sid)
    assert (code, out) == (2, "") and f"no section at reach {reach}: the dossier's reach is personal" in err
    assert "home: private, open, 2 line(s)" in _run(brain, capsys, "show", "--reach", "personal")[1]


NARROW = ("pushback: {state: divorcing}\nsources: [{ref: x, class: divorce}]\nthe divorce: [y]\n"
          "level: {masters: [tea], divorce: z}\n")


@pytest.mark.parametrize("strict", ["0", "1"])
def test_an_error_of_a_field_left_out_says_none_of_its_value(brain, capsys, monkeypatch, strict):
    monkeypatch.setenv("BRAIN_STRICT", strict)
    _card(brain, NARROW)
    for argv in (("show",), ("show", "--json")):
        code, out, err = _run(brain, capsys, *argv, "--reach", "everywhere")
        assert code == 1 and "divorc" not in out + err and "tea" in out
        assert "pushback" not in err and "an error in what this reach does not receive" in err
        code, out, err = _run(brain, capsys, *argv)   # own: the fields are received, not the values refused
        assert code == 1 and "divorc" not in out + err and "owner-card.pushback.state: its value is not valid" in err
    assert "'divorcing' not in" in _run(brain, capsys, "check")[1]


def test_a_value_of_another_type_is_left_out_below_personal(brain, capsys):
    _card(brain, "way_of_working: {goal: sell the house}\nlevel: {masters: [tea, {name: pottery, salary: big}],"
                 " discovering: glazes}\npriority: [sell the house]\n")
    for reach in ("everywhere", "own"):
        for argv in (("show",), ("show", "--json")):
            code, out, err = _run(brain, capsys, *argv, "--reach", reach)
            assert code == 1 and not [w for w in ("sell", "house", "salary", "pottery", "glazes") if w in out + err]
        doc = json.loads(_run(brain, capsys, "show", "--json", "--reach", reach)[1])
        assert doc["card"]["level"] == {"masters": ["tea"]} and "way_of_working" in doc["invalid"]
        assert "way_of_working" not in doc["left_out"]
    assert "sell the house" in _run(brain, capsys, "show", "--reach", "personal")[1]


@pytest.mark.parametrize("strict", ["0", "1"])   # an unknown key: a note, then an error
def test_a_private_sections_lines_and_the_quote_of_an_error_are_for_personal_only(brain, capsys, monkeypatch, strict):
    monkeypatch.setenv("BRAIN_STRICT", strict)
    _section(brain, "home", "v: 1\nsection: home\nlines: [{text: a shed, mood: gloomy}, {text: {debt: big}}]\n")
    for argv in (("show",), ("show", "--section", "home"), ("show", "--section", "home", "--json"), ("check",),
                 ("check", "--json")):
        out = "".join(_run(brain, capsys, *argv)[1:])
        assert not [w for w in ("a shed", "mood", "gloomy", "debt") if w in out]
    assert "home.yaml: owner-dossier.lines[1].text: its value is not valid" in out
    assert "home.yaml: an unknown field in lines[0] (its name is not printed)" in out
    code, out, err = _run(brain, capsys, "show", "--section", "home", "--json", "--reach", "personal")
    assert "lines[1].text: expected string, got dict" in err   # the rule it breaks, to mend it
    assert ("unknown field 'lines[0].mood'" in err) is (strict == "1")
    entry = next(e for e in owner.read_dossier(brain) if e.id == "home")
    assert [owner.content(entry, r) for r in ("everywhere", "own")] == [[], []]
    assert json.loads(out)["content"] == [{"text": "a shed", "mood": "gloomy"}, {"text": {"debt": "big"}}]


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
    ("constraints: [no task at 7 am, a budget of 55k EUR]\n", "constraints[1] holds an amount of money"),
])
def test_what_breaks_a_card(brain, text, said):
    errors = _card(brain, text).errors
    assert len(errors) == 1 and said in errors[0], errors


@pytest.mark.parametrize("rule", [
    "EUR 500", "CHF 1200", "2M€", "500 CAD", "¥5000", "500 francs", "$500", "2 000 €", "2.5k EUR", "€ 2k", "55k€",
    "3 million dollars", "2 millions d'euros", "1500 EUR/month", "EUR500", "500 eur", "₹900", "900 TRY",
    "500 US dollars", "2 million US dollars", "500 (EUR)", "euros 500", "500 Swiss francs", "500 fr", "Fr. 500",
    "SFr. 500", "kEUR 5", "500 RON", "500 zł", "Rs 500", "500 US$", "US$ 500", "500.- CHF", "500,-€", "500-euro",
    "EUR: 500", "500 pounds sterling", "£20", "2 Mio. EUR", "500 SEK"])
def test_an_amount_of_money_is_digits_beside_a_currency_whatever_the_order(brain, rule):
    (error,) = _card(brain, f"constraints: [\"no purchase over {rule}\"]\n").errors
    assert "constraints[0] holds an amount of money" in error and rule not in error


@pytest.mark.parametrize("rule", [
    "no task before 9:30", "2 evenings a week", "at most 3 kettles", "a 5k run every sunday", "10k steps", "8k screens",
    "never 3 all day", "no call before 9 or after 5", "2 try outs", "5 m of cloth", "no more than 1.5k",
    "no lifting over 20 pounds", "at most 2 pounds of tea", "a 30 sek pause", "2 cad sessions a day",
    "no call before 9, euros only", "not before 9 - Pesos cafe is closed", "no invoice in EUR. 2 calls a day"])
def test_a_rule_with_a_count_an_hour_or_a_bare_k_is_no_amount(brain, rule):
    assert _card(brain, f"constraints: [\"{rule}\"]\n").errors == []


def test_the_person_is_a_person_id_of_members_yaml(brain):
    (brain / "members.yaml").write_text(MEMBERS, encoding="utf-8")
    assert owner.check_card(brain, TODAY).errors == []
    (brain / "members.yaml").write_text(MEMBERS.replace("ada", "grace"), encoding="utf-8")
    (error,) = owner.check_card(brain, TODAY).errors
    assert "person 'ada' is no person_id of members.yaml" in error


@pytest.mark.parametrize("people", ["3", "[{person_id: [a]}]", "[3, {name: Ada}]", "{person_id: ada}"])
def test_a_members_yaml_of_another_shape_holds_no_person_and_raises_nothing(brain, people):
    (brain / "members.yaml").write_text(f"v: 1\npeople: {people}\n", encoding="utf-8")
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


TOKEN = "ghp_" + "a1B2c3D4e5" * 4


def test_a_secret_in_the_card_is_an_error_that_does_not_print_it(brain):
    (error,) = _card(brain, f"way_of_working: {TOKEN}\n").errors
    assert "looks like a secret" in error and TOKEN not in error


@pytest.mark.parametrize("reach", owner.REACHES)
def test_no_value_of_a_file_that_holds_a_secret_is_printed(brain, capsys, reach):
    _card(brain, f"way_of_working: {TOKEN}\ngoals: {{short: a tea book}}\n")
    _section(brain, "home", f"v: 1\nsection: home\nlines: [{{text: {TOKEN}}}, {{text: the kiln shed}}]\n")
    said = _said(brain, capsys, "home", "--reach", reach)
    assert "looks like a secret" in said
    assert not [w for w in (TOKEN, "tea book", "kiln shed") if w in said]


@pytest.mark.parametrize("v", ["", "v: \"1\"\n", "v: true\n", "v: 1.0\n", "v: [1]\n", "v: 0\n"])
def test_a_file_whose_v_is_not_the_integer_1_is_not_read(brain, capsys, v):
    (brain / owner.CARD).write_text(v + "person: ada\nupdated: 2026-01-12\nlevel: {masters: [secret craft]}\n",
                                    encoding="utf-8")
    entry = _section(brain, "home", v + "section: home\nlines: [{text: secret craft}]\n")
    card = owner.read_card(brain)
    assert card.data == {} and len(card.errors) == 1 and "the integer 1" in card.errors[0]
    assert (entry.doc.data, entry.state, entry.cls) == ({}, "unread", "confidential")
    assert "secret craft" not in _said(brain, capsys, "home")


@pytest.mark.parametrize("text, said", [
    ("2026: private matter\n", "not text"), ("on: private matter\n", "not text"),
    ("2026-01-01: private matter\n", "not text"), ("~: private matter\n", "not text"),
    ("lines: [{text: a, 7: private matter}]\n", "not text"), ("lines: !!set {private matter}\n", "a YAML type"),
    ("lines: [{text: !!binary aGVsbG8=}]\n", "a YAML type"), ("lines: &a [*a]\n", "an alias that holds itself"),
    ("lines: [&a {private matter: *a}]\n", "an alias that holds itself"),
    ("class: sealed\nclass: private\nlines: [{text: private matter}]\n", "written twice"),
    ("base: &b {private matter: x}\nlines: [{<<: *b}]\n", "a merge key (<<), which this format does not use"),
    pytest.param(f"private matter: 0x{'f' * 5000}\n", "a number too long", id="hex"),
])
@pytest.mark.parametrize("sid", ["health", "home"])
def test_a_yaml_these_formats_do_not_use_is_an_error_of_the_file_never_a_traceback(brain, capsys, sid, text, said):
    entry = _section(brain, sid, f"v: 1\nsection: {sid}\n{text}")
    assert entry.doc.data == {} and entry.state == "unread" and len(entry.doc.errors) == 1
    assert said in entry.doc.errors[0]
    (brain / owner.CARD).write_text(f"v: 1\nperson: ada\nupdated: 2026-01-12\n{text}", encoding="utf-8")
    assert owner.read_card(brain).data == {} and said in owner.read_card(brain).errors[0]
    for reach in owner.REACHES:
        assert "private matter" not in _said(brain, capsys, sid, "--reach", reach)


def test_an_alias_used_twice_is_read(brain):
    card = _card(brain, "level: {masters: &crafts [tea], discovering: *crafts}\n")
    assert card.errors == [] and card.data["level"] == {"masters": ["tea"], "discovering": ["tea"]}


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


def test_a_sources_day_is_its_last_commits_unless_the_file_changed_since(git_repo):
    doc = git_repo / "doc.md"
    doc.write_text("x\n", encoding="utf-8")
    run_git(git_repo, "add", "doc.md")
    run_git(git_repo, "commit", "-q", "-m", "doc")
    committed = date.fromisoformat(run_git(git_repo, "log", "-1", "--format=%cs").strip())
    then = 1767873600   # 2026-01-08 12:00 UTC: a checkout's file time says nothing of the text
    os.utime(doc, (then, then))
    assert owner._changed("doc.md#part", git_repo) == committed != date(2026, 1, 8)
    doc.write_text("another line\n", encoding="utf-8")
    os.utime(doc, (then, then))
    assert owner._changed("doc.md", git_repo) == date(2026, 1, 8)   # changed, not committed: the file's own day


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
        ("show", "--reach", "personal"), ("show", "--json", "--reach", "personal"),
        ("show", "--section", sid, "--reach", "personal"), ("show", "--section", sid, "--json", "--reach", "personal"),
        ("check",)))
    assert "private matter" not in said and "its lines are not printed" in said


@pytest.mark.parametrize("strict", ["0", "1"])
@pytest.mark.parametrize("sid", ["health", "home"])
def test_a_line_yaml_reads_as_a_key_is_placed_and_not_named(brain, capsys, monkeypatch, sid, strict):
    """« - a fact: its detail » is a mapping in YAML: the fact is then an unknown key, which a note would name."""
    monkeypatch.setenv("BRAIN_STRICT", strict)
    doc = _section(brain, sid, f"v: 1\nsection: {sid}\nlines:\n  - private matter: in March\nprivate thing: x\n").doc
    assert ("unknown field 'lines[0].private matter'" in " ".join(doc.errors + doc.warnings)) is (sid == "home")
    at = ("--reach", "personal")
    shown = (("show", *at), ("show", "--section", sid, "--json", *at)) if sid == "health" else ()
    said = "".join("".join(_run(brain, capsys, *argv)[1:]) for argv in (*shown, ("check",), ("check", "--json")))
    assert "private matter" not in said and "private thing" not in said
    assert "an unknown field in lines[0] (its name is not printed)" in said and "an unknown field in the file" in said


@pytest.mark.parametrize("text", [
    "home: treated for depression", "home: depression", "home: [depression]", "updated: depression",
    "pulled: depression", "class: depression", "class: [depression]", "section: depression",
    "lines: [{text: a, set: depression}]", "lines: [{text: [depression]}]", "lines: [depression]",
    "lines: depression", "depression: 2026", "\"Depression, says Dr. Grace\": 2026", "Class: depression",
    "lines: [{\"Depression, says Dr. Grace\": 2026}]", "lines[0].depression: x"])
@pytest.mark.parametrize("sid, declared", [("health", ""), ("home", "class: confidential\n")])
@pytest.mark.parametrize("strict", ["0", "1"])
def test_nothing_a_confidential_sections_file_holds_is_printed(brain, capsys, monkeypatch, sid, declared, strict, text):
    monkeypatch.setenv("BRAIN_STRICT", strict)
    declared = "" if text.startswith("class") else declared
    _section(brain, sid, f"v: 1\n{'' if text.startswith('section') else f'section: {sid}'}\n{declared}{text}\n")
    said = _said(brain, capsys, sid, "--reach", "personal")
    assert "depress" not in said.lower() and "Grace" not in said and "Dr" not in said
    assert f"{sid}: confidential, open" in said


def test_an_error_in_a_confidential_section_gives_the_path_and_an_unknown_key_its_place(brain):
    entry = _section(brain, "health", "v: 1\nsection: health\nhome: x\nlines: [{text: a, set: y, z: 1}]\n\"a. b\": c\n")
    name = f"{owner.DOSSIER}/health.yaml"
    said = " ".join(entry.doc.errors + entry.doc.warnings)
    assert f"{name}: owner-dossier.home: its value is not valid" in said
    assert f"{name}: owner-dossier.lines[0].set: its value is not valid" in said
    assert "an unknown field in lines[0] (" in said and "an unknown field in the file (" in said


def test_the_home_and_the_updated_of_a_section_are_given_when_they_are_valid(brain, capsys):
    head = "v: 1\nsection: health\nlines: [{text: a}]\n"
    for text, want in (("home: anthropos\nupdated: 2026-01-12\n", ("anthropos", "2026-01-12")), ("", ("local", None)),
                       ("home: x\nupdated: 2026-01-12 10:00:00\n", (None, None)),
                       ("updated: \"20260112\"\n", ("local", None))):
        _section(brain, "health", head + text)
        row = json.loads(_run(brain, capsys, "show", "--section", "health", "--json", "--reach", "personal")[1])
        assert (row["home"], row["updated"]) == want and "content" not in row


@pytest.mark.parametrize("key", ["Class: confidential", "CLASS: sealed", "\" class \": confidential", "class:",
                                 "\"class:\": confidential", "Class: private"])
def test_a_class_key_spelt_otherwise_or_empty_makes_the_section_confidential(brain, capsys, key):
    entry = _section(brain, "home", f"v: 1\nsection: home\n{key}\nlines: [{{text: a private matter}}]\n")
    assert entry.cls == "confidential" and len(entry.doc.errors) == 1 and "class" in entry.doc.errors[0]
    assert "private matter" not in _said(brain, capsys, "home", "--reach", "personal")


@pytest.mark.parametrize("key", ["section: health", "section: mental", "section: Health", "section: garden",
                                 "section: null", "section: [health]", "section:", "Section: health",
                                 "section: home\nSection: health"])
def test_a_file_whose_section_key_names_another_section_is_held_to_the_stricter_floor(brain, capsys, key):
    """A health section saved, or copied, as home.yaml."""
    run_git(brain, "init", "-q")
    text = f"v: 1\n{key}\nlines: [{{text: a private matter}}, {{text: a, set: private matter}}]\nprivate matter: x\n"
    entry = _section(brain, "home", text)
    assert entry.cls == "confidential" and entry.doc.errors
    said = _said(brain, capsys, "home", "--reach", "personal")
    assert "private matter" not in said and "home: confidential, open" in said
    assert "tracked by git" not in said
    run_git(brain, "add", "-A")
    assert "home.yaml: confidential, tracked by git in clear" in _run(brain, capsys, "check")[1]


def test_a_section_key_that_names_another_private_section_keeps_the_file_private(brain):
    assert _section(brain, "home", "v: 1\nsection: time\nlines: [{text: a}]\n").cls == "private"
    assert _section(brain, "health", "v: 1\nsection: home\nlines: [{text: a}]\n").cls == "confidential"


def test_a_line_that_carries_a_class_makes_its_section_confidential(brain):
    entry = _section(brain, "home", "v: 1\nsection: home\nlines: [{text: a, class: confidential}]\n")
    assert entry.cls == "confidential" and owner.content(entry, "personal") == []


def test_a_private_section_is_read_on_demand(brain, capsys):
    at = ("--reach", "personal")
    code, out, _ = _run(brain, capsys, "show", "--section", "home", *at)
    assert code == 0 and "  - the kiln shed is shared with a neighbour\n  - docs/tea-house.md" in out
    code, out, _ = _run(brain, capsys, "show", "--section", "home", "--json", *at)
    assert json.loads(out)["content"][1] == {"ref": "docs/tea-house.md"}
    code, _, err = _run(brain, capsys, "show", "--section", "garden", *at)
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


@pytest.mark.parametrize("sid, text, held", [
    ("health", "v: 1\nsection: health\nclass: sealed\nhome: anthropos\nupdated: 2026-01-12\npulled: 2026-01-12\n",
     False),
    ("health", "v: 1\nsection: health\nlines: []\n", False),
    ("health", "v: 1\nsection: health\nsince March: x\n", True),
    ("health", "v: 1\nsection: health\nlines: [a]\n", True), ("health", "v: 1\nsection: health\nlines: a\n", True),
    ("health", "v: 1\nsection: health\nhome: treated\n", True), ("health", "v: 2\n", True), ("health", "a: [\n", True),
    ("health", "v: 1\nsection: health\n# treated since March\nlines: []\n", True),
    ("health", "v: 1\nsection: health\nlines:\n#  - {text: treated}\n", True),
    ("health", "v: 1\nsection: health\nlines: &treated []\n", True),
    ("health", "%treated since March\n---\nv: 1\nsection: health\n", True),
    ("home", "v: 1\nsection: home\n# a note\n", False),
    ("home", "v: 2\nclass: confidential\n", True), ("home", "v: 1\nsection: home\nlines: [{text: a}]\n", False)])
def test_what_a_confidential_section_holds_beyond_its_envelope_is_refused_in_git(brain, sid, text, held):
    run_git(brain, "init", "-q")
    _section(brain, sid, text)
    run_git(brain, "add", "-A")
    entry = next(e for e in owner.check_dossier(brain) if e.id == sid)
    assert any("tracked by git in clear" in e for e in entry.doc.errors) is held


def test_a_sealed_section_whose_clear_file_git_still_tracks_is_refused(brain):
    run_git(brain, "init", "-q")
    _section(brain, "health", "v: 1\nsection: health\nlines: [{text: x}]\n")
    run_git(brain, "add", "-A")
    (brain / owner.DOSSIER / "health.yaml").rename(brain / owner.DOSSIER / "health.yaml.age")
    entry = owner.check_dossier(brain)[1]
    assert entry.state == "sealed" and "tracked by git in clear" in entry.doc.errors[0]
    run_git(brain, "add", "-A")
    assert owner.check_dossier(brain)[1].doc.errors == []


def test_check_does_not_call_a_sealed_dossier_missing(tmp_path, capsys):
    code, out, _ = _run(tmp_path, capsys, "check")
    assert code == 0 and f"no {owner.CARD} nor {owner.DOSSIER}/ here" in out
    (tmp_path / owner.DOSSIER).mkdir(parents=True)
    (tmp_path / owner.DOSSIER / "health.yaml.age").write_bytes(b"sealed")
    code, out, _ = _run(tmp_path, capsys, "check")
    assert code == 0 and "here" not in out


def test_a_file_of_the_dossier_that_is_no_sections_is_an_error_and_a_foreign_name_is_not_printed(brain, capsys):
    folder = brain / owner.DOSSIER
    for name in ("README.md", "health.yaml.age", "garden.yaml.age"):   # what the folder may hold
        (folder / name).write_text("x", encoding="utf-8")
    assert owner.strays(brain) == []
    (folder / "sub").mkdir()
    near = ("health.yml", "Mental.yml", "home.yaml.bak")
    for name in (*near, "divorce papers.txt", "health-divorce.yml", "sub/home.yaml"):
        (folder / name).write_text("x", encoding="utf-8")
    code, out, _ = _run(brain, capsys, "check")
    assert code == 1 and "divorce" not in out and "sub" not in out
    assert all(f"error: {owner.DOSSIER}/{n}: no section's file" in out for n in near)
    assert "3 other file(s) that are no section's" in out and "4 error(s)" in out


def test_a_sections_name_in_another_case_is_no_sections(brain):
    """Its file alone: where the system tells no case apart (Windows, macOS) it is read as the section's too."""
    (brain / owner.DOSSIER / "Mental.yaml").write_text("x", encoding="utf-8")
    (said,) = owner.strays(brain)
    assert said.startswith(f"{owner.DOSSIER}/Mental.yaml: no section's file")


def test_a_readme_is_text_and_gits_own_files_go_one_folder_up(brain):
    folder = brain / owner.DOSSIER
    for name in ("README", "README.txt", "README.md"):
        (folder / name).write_text("x", encoding="utf-8")
    assert owner.strays(brain) == []
    for name in ("README.yaml", "README.yml", "README.age", ".gitignore"):
        (folder / name).write_text("x", encoding="utf-8")
    git, rest = owner.strays(brain)
    assert git == f"{owner.DOSSIER}/.gitignore: no section's file: move it one folder up, to notes/owner/"
    assert "3 other file(s)" in rest


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs a user file modes stop")
@pytest.mark.parametrize("folder, mode", [(owner.DOSSIER, 0), (owner.DOSSIER, 0o400), (owner.FOLDER, 0)])
def test_a_folder_this_user_may_not_read_is_an_error_never_a_traceback_nor_an_empty_one(brain, capsys, folder, mode):
    (brain / folder).chmod(mode)
    try:
        at = ("--reach", "personal")
        said = [_run(brain, capsys, *argv) for argv in (("check",), ("show", *at), ("show", "--section", "home", *at))]
        rows = json.loads(_run(brain, capsys, "show", "--json", *at)[1])["dossier"]
    finally:
        (brain / folder).chmod(0o755)
    error = f"{owner.DOSSIER}/: the folder cannot be read (PermissionError)"
    assert [code for code, _, _ in said] == [1, 1, 1] and all((out + err).count(error) == 1 for _, out, err in said)
    assert f"{owner.DOSSIER}/: not read" in said[1][1]
    assert {(r["class"], r["state"]) for r in rows} == {("confidential", "unread")}
    card = f"{owner.CARD}: not readable YAML (PermissionError)"
    assert (card in said[0][1]) is (card in said[1][2]) is (folder == owner.FOLDER)


def test_check_says_when_there_is_nothing_to_check(brain, capsys):
    code, out, _ = _run(brain, capsys, "check", "--json")
    assert code == 0 and json.loads(out) == {"files": 2, "errors": [], "warnings": []}
    shutil.rmtree(brain / "notes" / "owner")
    code, out, _ = _run(brain, capsys, "check")
    assert code == 0 and "0 file(s)" in out and "no notes/owner/card.yaml" in out


def test_check_counts_the_sealed_sections_and_exits_1_on_an_error_in_json_too(brain, capsys):
    code, out, _ = _run(brain, capsys, "check", "--json")
    before = json.loads(out)["files"]
    assert code == 0
    for sid, suffix in (("mental", ".age"), ("admin", ".gpg"), ("legacy", ".pgp")):
        (brain / owner.DOSSIER / f"{sid}.yaml{suffix}").write_text("sealed\n", encoding="utf-8")
    entries = {e.id: e.state for e in owner.read_dossier(brain)}
    assert [entries[sid] for sid in ("mental", "admin", "legacy")] == ["sealed"] * 3
    code, out, _ = _run(brain, capsys, "check", "--json")
    assert code == 0 and json.loads(out)["files"] == before + 3
    (brain / owner.DOSSIER / "time.yaml").write_text("v: 1\nsection: home\n", encoding="utf-8")
    code, out, _ = _run(brain, capsys, "check", "--json")
    assert code == 1 and json.loads(out)["errors"]


def test_a_field_whose_value_breaks_the_format_is_not_said_left_out_by_the_reach(brain, capsys):
    _card(brain, "priority: [sell the house]\nlevel: {masters: [tea]}\n")
    code, out, _ = _run(brain, capsys, "show", "--reach", "own")
    assert code == 1 and "not shown, its value breaks the format: priority" in out
    assert "priority" not in out.partition("left out at this reach")[2].partition("\n")[0]
