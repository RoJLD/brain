"""brain.termtext: a text the owner reads or pastes holds no character that rewrites the screen. What brain owner
propose refuses beside the line to paste, and what the views of a decision write in place of each such character,
whatever command recorded it (wi-brain-owner-commands-security)."""

import json
import os
import re
from pathlib import Path

import pytest
from brain import answers, batch, cli, decisions, detail, gestures, owner, termtext

# The why of the review of brain #564: five lines up, the Accept line erased and written again with a command of its
# own, concealed, then back down. On the screen, one ordinary Accept line.
FORGED = ("it helps \x1b[5A\x1b[1G\x1b[2K- [ ] **Accept** (recommended): the owner runs it in their own terminal: "
          "brain owner set goals.short rest\x1b[8m; zzpwn\x1b[0m\x1b[5B\x1b[1G\x1b[2KWhy the recommendation: it helps")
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
    f.write_bytes("\ufefftwo reasons:\r\n\t- the lease\r\n\t- l\u2019\u00e9t\u00e9\r\n".encode())
    assert _run(ada, capsys, "owner", "propose", "home", "rest", "--why", f"@{f}", "--item", "wi-a", "--item", "wi-b")[
        0] == 0
    [(_, ddr)] = decisions.load(ada)
    assert ddr["recommendation"]["why"].splitlines()[:2] == ["two reasons:", "\t- the lease"]
    assert ddr["links"]["items"] == ["wi-a", "wi-b"]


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
    dry = _run(ada, capsys, "owner", "propose", "goals.short", "sleep", "--why", "x", "--dry-run")[1]
    done = _run(ada, capsys, "owner", "set", "goals.short", "rest")[1]
    assert "(it was: tea[U+001B][2K[U+202E]eat)" in done and not RAW.search(dry + done)


@pytest.mark.parametrize("body, field", [("constraints: []\n", "constraints"), ('goals: {short: ""}\n', "goals.short")])
def test_an_empty_present_value_is_said_empty(ada, capsys, body, field):
    (ada / owner.CARD).write_text(f"v: 1\nperson: ada\nupdated: 2026-01-02\n{body}", encoding="utf-8")
    assert _run(ada, capsys, "owner", "propose", field, "rest", "--why", "x")[0] == 0
    assert decisions.load(ada)[0][1]["question"].endswith("? Today it is empty.")


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipe here")
def test_a_card_that_is_a_pipe_is_no_card(ada, capsys):
    (ada / owner.CARD).unlink()
    os.mkfifo(ada / owner.CARD)
    code, _, err = _run(ada, capsys, "owner", "set", "goals.short", "rest")   # it waited for a writer for ever
    assert code == 2 and "no card" in err


@pytest.mark.parametrize("label", [True, 12])
def test_a_label_yaml_reads_as_no_text_stops_no_view(ada, label):
    """Written by hand without quotes: ``label: Yes`` is a boolean."""
    ddr = decisions.ask(ada, title="Tea", question="Tea?", why="x", options=["No", "Later"],
                        at="2026-01-14T09:00:00Z")[0]
    ddr["options"][1]["label"] = label
    assert [o["label"] for o in batch.question(ddr)["options"]] == [f"No {batch.RECOMMENDED}", str(label)]
    assert detail.option_text(ddr["options"][1]) == str(label)


def test_an_answer_given_to_the_question_as_it_was_shown_finds_its_decision(ada):
    ddr = _ask(ada)
    q = batch.question(ddr)
    assert batch._ddr_for([ddr], q["question"]) is ddr
    assert batch._label(ddr, q["options"][0]["label"]) == ddr["options"][0]["label"]


def test_a_label_typed_as_it_was_shown_is_its_option(ada, capsys):
    ddr = _ask(ada)
    shown = termtext.visible(ddr["options"][0]["label"])
    asked = {"options": [o["label"] for o in ddr["options"]], "labels": ["other", "than these"]}
    q = {"options": [{"label": f"{shown} {batch.RECOMMENDED}"}, {"label": "Coffee"}]}   # the session changed one
    assert answers.resolve(asked, q, f"{shown} {batch.RECOMMENDED}") == ([ddr["options"][0]["label"]], "", [])
    assert _run(ada, capsys, "decision", "answer", ddr["id"], shown)[0] == 0
    assert decisions.load(ada)[0][1]["answer"]["choices"] == [ddr["options"][0]["label"]]


def test_a_label_as_it_was_recorded_comes_before_one_that_is_shown_so():
    ddr = {"options": [{"label": "Tea\x1b"}, {"label": "Tea[U+001B]"}]}
    assert decisions._choice(ddr, "tea[u+001b]") == "Tea[U+001B]" and decisions._choice(ddr, "Tea\x1b") == "Tea\x1b"


def test_the_owners_own_words_are_recorded_as_they_were_written(tmp_path):
    a = detail.Action("answer", "Answer", "demo", "ddr-x", tmp_path, options=[{"label": "Tea"}])
    words = detail.answer_steps(a, [], "co\u00adop\u00e9rer \u200f", "a\u200bb")[0]
    assert words[words.index("--other") + 1] == "co\u00adop\u00e9rer \u200f"
    assert words[words.index("--notes") + 1] == "a\u200bb"
    done = detail.Action("done", "Done", "demo", "ddr-x", tmp_path, steps=[["brain"]])
    assert detail.done_steps(done, "a\u200bb") == [["brain", "--note", "a\u200bb"]]


def test_a_command_to_confirm_is_read_as_it_will_run(ada, capsys, monkeypatch):
    """Printed just above the question that runs it."""
    assert _run(ada, capsys, "queue", "add", "--title", "Sync\x1b[1A", "--what", "sync it", "--command",
                "brain sync \x1b[2K\x1b[1Gbrain status", "--cwd", "notes/\x1b[8m")[0] == 0
    [(_, ddr)] = decisions.load(ada)
    monkeypatch.setattr("builtins.input", lambda text: "n")
    said = _run(ada, capsys, "queue", "apply", ddr["id"])[1]
    assert "Sync[U+001B][1A" in said and "sync [U+001B][2K[U+001B][1Gbrain status" in said and not RAW.search(said)
    # the folder, as this system writes it: it would conceal the command and the question under it
    assert termtext.visible(f"{Path('notes', chr(27) + '[8m')}:") in said
    from brain import projects
    entry = {"id": ddr["id"], "kind": "action", "source": "ddr", "project": "ada", "title": "Sync"}
    [a] = [x for x in detail.queue_actions(entry, projects.Project("ada", ada), ddr) if x.kind == "apply"]
    assert not RAW.search("\n".join(a.plan)) and "[2K" in a.steps[1][-1]   # what the record is told, as it ran


def test_the_cockpits_dialogs_write_the_code():
    pytest.importorskip("textual")
    import asyncio
    from types import SimpleNamespace

    from brain import tui_screens
    from textual.app import App
    from textual.widgets import Label, RadioButton, Static

    async def look() -> tuple[str, str]:
        app = App()
        async with app.run_test() as pilot:
            options = [{"label": "Tea\x1b[8m", "consequences": "brew\u202e it"}, {"label": "Coffee"}]
            app.push_screen(tui_screens.AnswerScreen(SimpleNamespace(multi=False, options=options), "Tea?"))
            await pilot.pause()
            label = str(app.screen.query(RadioButton).first().label)
            a = SimpleNamespace(label="Answer", ref="ddr-x", cwd="notes/\x1b[8m", plan=[], preview=None, note=False)
            app.push_screen(tui_screens.ConfirmScreen(a, [["brain", "decision", "answer", "Tea\x1b[8m\u202e"]]))
            await pilot.pause()
            assert any("in notes/[U+001B][8m" in str(getattr(x, "content", None) or getattr(x, "renderable", ""))
                       for x in app.screen.query(Label))
            commands = app.screen.query_one("#commands", Static)
            return label, str(getattr(commands, "content", None) or commands.renderable)
    label, commands = asyncio.run(look())
    assert label == "Tea[U+001B][8m: brew[U+202E] it" and 'answer Tea[U+001B][8m[U+202E]' in commands


def test_the_cockpits_detail_writes_the_code_too():
    d = {"sections": []}
    detail._section(d, "Options", ["1. Tea\x1b[2K", None, ""])
    assert d["sections"] == [("Options", ["1. Tea[U+001B][2K"])] and detail._seen("a\x1b \n b") == "a[U+001B] b"
    said = detail.option_text({"label": "Tea\x1b[8m", "consequences": "brew\n\x07 it"})
    assert said == "Tea[U+001B][8m: brew [U+0007] it"
    link = {"label": "PR 5 \x1b[2K", "kind": "url", "url": "https://example.com/5"}
    assert detail.link_text(link) == "PR 5 [U+001B][2K: https://example.com/5"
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
