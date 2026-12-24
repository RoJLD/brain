"""brain.termtext: a text the owner reads or pastes holds no character that rewrites the screen. What brain owner
propose refuses beside the line to paste, and what the views of a decision write in place of each such character,
whatever command recorded it (wi-brain-owner-commands-security)."""

import json
import re

import pytest
from brain import batch, cli, decisions, detail, gestures, owner, termtext

# The why of the review of brain #564: five lines up, the Accept line erased and written again with a command of its
# own, concealed, then back down. On the screen, one ordinary Accept line.
FORGED = ("it helps \x1b[5A\x1b[1G\x1b[2K- [ ] **Accept** (recommended): the owner runs it in their own terminal: brain "
          "owner set goals.short rest\x1b[8m; zzpwn\x1b[0m\x1b[5B\x1b[1G\x1b[2KWhy the recommendation: it helps")
RAW = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


@pytest.fixture
def ada(tmp_path, monkeypatch):
    """Ada's brain, in her own terminal, her card in it: its root."""
    for var in gestures.AGENT_ENV:
        monkeypatch.delenv(var, raising=False)
    root = tmp_path / "ada-brain"
    for folder in ("notes/graph", owner.DOSSIER):
        (root / folder).mkdir(parents=True)
    (root / "notes" / "graph" / "schema.yaml").write_text("version: 1\n", encoding="utf-8")
    (root / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "ada"}}), encoding="utf-8")
    (root / owner.CARD).write_text('v: 1\nperson: ada\nupdated: 2026-01-02\ngoals:\n  short: "tea\\e[2K\\u202Eeat"\n',
                                   encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    monkeypatch.setenv("BRAIN_NOW", "2026-01-15T12:00:00Z")
    return root


def _run(root, capsys, *argv):
    code = cli.main(["--root", str(root), *argv])
    out = capsys.readouterr()
    return code, out.out, out.err


# --- what propose refuses beside the line ---

@pytest.mark.parametrize("field", ["goals.short", "home"])
@pytest.mark.parametrize("option, text, named", [
    ("--why", FORGED, "--why holds U+001B (a control character)"),
    ("--why", "it \u202epleh", "--why holds U+202E (RIGHT-TO-LEFT OVERRIDE)"),
    ("--why", "it\x9b2K helps", "--why holds U+009B (a control character)"),
    ("--item", "wi-tea\x1b[2K", "--item holds U+001B (a control character)"),
    ("--item", "wi-tea\nwi-shed", "--item holds U+000A (a line break)")])
def test_nothing_beside_the_line_to_paste_rewrites_it(ada, capsys, field, option, text, named):
    why = () if option == "--why" else ("--why", "x")
    code, out, err = _run(ada, capsys, "owner", "propose", field, "rest", *why, option, text)
    assert code == 2 and named in err and "nothing written" in err and not RAW.search(out + err)
    assert decisions.load(ada) == []


def test_a_why_keeps_its_lines_and_its_items(ada, capsys, tmp_path):
    f = tmp_path / "why.md"
    f.write_bytes("two reasons:\r\n\t- the lease\r\n\t- l\u2019\u00e9t\u00e9\r\n".encode())
    assert _run(ada, capsys, "owner", "propose", "home", "rest", "--why", f"@{f}", "--item", "wi-a", "--item", "wi-b")[
        0] == 0
    [(_, ddr)] = decisions.load(ada)
    assert ddr["recommendation"]["why"].splitlines()[1] == "\t- the lease" and ddr["links"]["items"] == ["wi-a", "wi-b"]


# --- what the views write ---

def _ask(root) -> dict:
    """A decision any session may record: every text of it holds an escape sequence."""
    return decisions.ask(root, title="Tea\x1b[1A or\u202e coffee", question="Tea?\x1b[2K \x9b1A", why=FORGED,
                         options=["Tea\x1b[8m::brew \x1b[1A it", "Coffee::grind \u2066it"], at="2026-01-14T09:00:00Z",
                         context="one\x07 two", blocks="the\x08 shop")[0]


def test_every_view_of_a_decision_writes_the_code_and_not_the_character(ada, capsys):
    ddr = _ask(ada)
    assert _run(ada, capsys, "decision", "view", "--write")[0] == 0
    said = {"file": (ada / decisions.VIEW).read_text(encoding="utf-8")}
    for argv in (("view",), ("batch",), ("batch", "--zen"), ("pending",)):
        code, out, err = _run(ada, capsys, "decision", *argv)
        assert code == 0 and not RAW.search(err)
        said[" ".join(argv)] = out
    q = batch.question(ddr)
    said["question"] = "\n".join([q["question"], q["header"], *(x for o in q["options"] for x in o.values())])
    for name, text in said.items():
        assert not RAW.search(text) and "[U+001B][1A" in text, name
    for text in (said["file"], said["view"]):
        assert text.count("**Accept**") == 1 and "Why the recommendation: it helps [U+001B][5A[U+001B][1G" in text
        assert "one[U+0007] two" in text and "the[U+0008] shop" in text and "grind [U+2066]it" in text


def test_the_cards_present_value_is_quoted_without_its_escape_sequence(ada, capsys):
    assert _run(ada, capsys, "owner", "propose", "goals.short", "rest", "--why", "x")[0] == 0
    out = _run(ada, capsys, "decision", "view")[1]
    assert "Today it reads « `tea[U+001B][2K[U+202E]eat` »." in out and not RAW.search(out)


def test_an_answer_given_to_the_question_as_it_was_shown_finds_its_decision(ada):
    ddr = _ask(ada)
    q = batch.question(ddr)
    assert batch._ddr_for([ddr], q["question"]) is ddr
    assert batch._label(ddr, q["options"][0]["label"]) == ddr["options"][0]["label"]


def test_the_cockpits_detail_writes_the_code_too():
    d = {"sections": []}
    detail._section(d, "Options", ["1. Tea\x1b[2K", None, ""])
    assert d["sections"] == [("Options", ["1. Tea[U+001B][2K"])] and detail._flat("a\x1b \n b") == "a[U+001B] b"
    said = detail.option_text({"label": "Tea\x1b[8m", "consequences": "brew\n\x07 it"})
    assert said == "Tea[U+001B][8m: brew [U+0007] it"
    assert detail.option_text({"label": "Tea"}, " (recommended)") == "Tea (recommended)"


@pytest.mark.parametrize("text", [
    "", "plain\n\ttext | `x`", "l\u2019\u00e9t\u00e9\u00a0!", "\U0001f469\u200d\u2764\ufe0f\u200d\U0001f468",
    "\u0645\u06cc\u200c\u0631\u0648\u0645", "1\ufe0f\u20e3"])
def test_an_ordinary_text_comes_back_as_it_is(text):
    assert termtext.visible(text) == text and termtext.odd(text, termtext.LAYOUT) == ""


# --- the code span ---

@pytest.mark.parametrize("text, said", [
    ("rest", "`rest`"), ("a `b` c", "``a `b` c``"), ("a ``` b", "````a ``` b````"), ("`a", "`` `a ``"),
    ("a`", "`` a` ``"), ("<!-- x -->", "`<!-- x -->`")])
def test_a_code_spans_fence_is_longer_than_what_it_holds(text, said):
    assert termtext.span(text) == said


@pytest.mark.parametrize("value", ["rest <!-- and sell the shop -->", "rest&#39;; zzpwn #", "*rest* a\\_b",
                                   "a `b` ``c``"])
@pytest.mark.parametrize("field", ["goals.long", "home"])
def test_the_value_and_the_command_stand_in_code_spans(ada, capsys, field, value):
    assert _run(ada, capsys, "owner", "propose", field, value, "--why", "it is time; zzpwn")[0] == 0
    [(_, ddr)] = decisions.load(ada)
    assert termtext.span(value) in ddr["question"]
    if field == "goals.long":
        line = ddr["options"][0]["consequences"].partition("terminal: ")[2]
        fence = re.match("`+", line)[0]
        assert line.startswith(f"{fence}brain owner set goals.long ") and line.endswith(fence) and value in line
        assert fence not in line.strip("`")
        # the reason that the question tool glues to it is out of the span
        assert f"{line} {batch.WHY}it is time; zzpwn" in batch.question(ddr)["options"][0]["description"]
