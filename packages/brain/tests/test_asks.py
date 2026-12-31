"""A session's question to the owner left unanswered (wi-brain-archive-gate, brain.asks): the wrap-up's ask, an open
question tool, a closing question; cleared by the owner's own message only (never another session's, a notice or the
app's reminder), or by a later wrap-up without a question in a turn another session's message started (a relayed
answer). Invented transcripts under a temporary CLAUDE_CONFIG_DIR, as Claude Code writes them (turnOrigin, isMeta)."""

import json
import os
import time

import pytest
from brain import asks

WRAP = "mcp__ccd_turn__wrap_up"


def owner(text, at="2026-12-08T10:00:00Z", **more):
    return {"type": "user", "timestamp": at, "turnOrigin": "human", "message": {"role": "user", "content": text},
            **more}


def peer(text="Another Claude session sent a message: go", at="2026-12-08T10:00:00Z"):
    return {"type": "user", "timestamp": at, "turnOrigin": "peer", "isMeta": True,
            "message": {"role": "user", "content": text}}


def notice(origin="host_synthetic", text="<system-reminder>The session you started finished a turn</system-reminder>",
           at="2026-12-08T10:00:00Z"):
    return {"type": "user", "timestamp": at, "turnOrigin": origin, "message": {"role": "user", "content": text}}


def wrap(ask="", blocked=False, recap="Done.", at="2026-12-08T11:04:00Z"):
    inp = {"recap": recap, **({"ask": ask} if ask else {}), **({"blocked": True} if blocked else {})}
    return {"type": "assistant", "timestamp": at, "message": {"content": [
        {"type": "tool_use", "id": "w1", "name": WRAP, "input": inp}]}}


def said(text, at="2026-12-08T11:05:00Z"):
    return {"type": "assistant", "timestamp": at, "message": {"stop_reason": "end_turn",
                                                              "content": [{"type": "text", "text": text}]}}


def question(tid="q1", text="Which host first?", at="2026-12-08T11:06:00Z"):
    return {"type": "assistant", "timestamp": at, "message": {"content": [
        {"type": "tool_use", "id": tid, "name": "AskUserQuestion", "input": {"questions": [{"question": text}]}}]}}


def answer(tid="q1", said="A", error=False, answers=True):
    """A question tool's result, as the app writes it: the answers beside the text the model reads."""
    text = f'Your questions have been answered: "Which host first?"="{said}".'
    return {"type": "user", "toolUseResult": {"questions": [], "answers": {"Which host first?": said} if answers else {}},
            "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": text,
                                     **({"is_error": True} if error else {})}]}}


def test_a_wrap_up_ask_with_nothing_after_is_pending():
    p = asks.read([owner("build it"), wrap("Je lance la v1 ?"), said("Je lance la v1 ?")])
    assert p["kind"] == "wrap-up" and p["text"] == "Je lance la v1 ?" and p["at"] == "2026-12-08T11:04:00Z"
    assert p["blocked"] is False


def test_the_owners_message_answers_it_even_after_the_apps_reminder():
    reply = owner("<system-reminder>\nLinked sessions now: x\n</system-reminder>\nOui, lance la v1")
    assert asks.read([owner("build it"), wrap("Je lance la v1 ?"), reply]) is None
    blocks = owner([{"type": "text", "text": "<system-reminder>x</system-reminder>"}, {"type": "text", "text": "go"}])
    assert asks.read([owner("build it"), wrap("Go?"), blocks]) is None


@pytest.mark.parametrize("rec", [
    owner("<system-reminder>The user started your proposal task_1</system-reminder>"),   # the app, under human
    owner("This session is being continued from a previous conversation that ran out of context."),
    owner("go", isCompactSummary=True),
    owner("go", isMeta=True),
    notice(),
    notice("task_notification", "<task-notification><task-id>b1</task-id></task-notification>"),
    notice("scheduled", "Ada chose 2 pm: start the lots"),
    peer(),
])
def test_what_is_not_the_owners_message_leaves_it_pending(rec):
    p = asks.read([owner("build it"), wrap("Go?"), rec])
    assert p and p["text"] == "Go?"


def test_a_later_wrap_up_without_a_question_clears_it_only_after_another_sessions_message():
    relayed = asks.read([owner("x"), wrap("Go?"), peer("Another Claude session sent a message: Ada says go"),
                         wrap(recap="Merged.")])
    assert relayed is None
    noticed = asks.read([owner("x"), wrap("Go?"), notice(), wrap(recap="A child reported.")])
    assert noticed["text"] == "Go?"
    newer = asks.read([owner("x"), wrap("Go?"), notice(), wrap("And now this?")])
    assert newer["text"] == "And now this?"


def offer(*actions, ask="Archive this session?", blocked=False, at="2026-12-08T11:20:00Z"):
    """A wrap-up as the app draws it: its question and its buttons (an app action, or a reply's label)."""
    rec = wrap(ask, blocked=blocked, at=at)
    rec["message"]["content"][0]["input"]["actions"] = list(actions)
    return rec


ARCHIVE_ONLY = {"action": "archive"}


def test_a_wrap_up_that_only_offers_the_archive_waits_on_nothing():
    """The app's mark, its one action is archive, whatever the button's label."""
    assert asks.read([owner("build it"), offer(ARCHIVE_ONLY), said("Archive this session?")]) is None
    assert asks.read([owner("build it"), offer({**ARCHIVE_ONLY, "label": "Close it"})]) is None


@pytest.mark.parametrize("rec", [
    offer(ARCHIVE_ONLY, {"label": "Keep it open"}), offer({"label": "Archive"}), offer({"action": "merge"}), offer(),
    offer(ARCHIVE_ONLY, blocked=True), offer("archive"), offer(ARCHIVE_ONLY, ARCHIVE_ONLY),
])
def test_any_other_wrap_up_question_still_waits(rec):
    assert asks.read([owner("build it"), rec, said("Done.")])["text"] == "Archive this session?"


def test_an_offer_of_the_archive_hides_no_closing_question():
    """The last line of the message still counts, but the offer said again, word for word."""
    for again in ("Archive this session?", "Done.\n\n**archive  this session?**", "Done."):
        assert asks.read([owner("build it"), offer(ARCHIVE_ONLY), said(again)]) is None
    p = asks.read([owner("build it"), offer(ARCHIVE_ONLY), said("Merged.\nShall I publish the v2?")])
    assert (p["kind"], p["text"]) == ("closing", "Shall I publish the v2?")
    assert asks.read([owner("build it"), offer(ARCHIVE_ONLY), said("Archive it, or keep it until the CI is green?")])


def test_an_offer_of_the_archive_hides_no_earlier_question():
    """It asks nothing: an earlier question goes on waiting, but in the turn of an answer another session relayed, which
    clears it as a wrap-up without a question does."""
    first = [owner("build it"), wrap("Je lance la v1 ?")]
    assert asks.read([*first, notice(), offer(ARCHIVE_ONLY)])["text"] == "Je lance la v1 ?"
    assert asks.read([*first, offer(ARCHIVE_ONLY)])["text"] == "Je lance la v1 ?"
    assert asks.read([*first, peer(), offer(ARCHIVE_ONLY)]) is None
    assert asks.read([*first, notice(), queued("peer", "Another Claude session sent a message: Ada says go"),
                      offer(ARCHIVE_ONLY)]) is None
    assert asks.read([*first, owner("oui"), offer(ARCHIVE_ONLY)]) is None
    assert asks.read([*first, peer(), wrap()]) is None   # a wrap-up without a question: an answer relayed, as before
    assert asks.read([owner("x"), question(), notice(), offer(ARCHIVE_ONLY)])["kind"] == "question"


def test_an_earlier_question_is_found_behind_an_offer_of_the_archive(projects, monkeypatch):
    """The offer settles nothing, a real question above its button neither: more of the file than its tail is read."""
    monkeypatch.setattr(asks, "TAILS", (600,))
    f = projects / "s1.jsonl"
    write(f, [owner("build it"), wrap("Je lance la v1 ?"), notice(text="x" * 900), offer(ARCHIVE_ONLY)])
    assert asks.pending(f)["text"] == "Je lance la v1 ?"
    write(f, [owner("build it"), wrap("Je lance la v1 ?"), notice(text="x" * 900), offer(ARCHIVE_ONLY, ask=ROLL_BACK)])
    got = asks.pending(f)
    assert got["text"] == f"Je lance la v1 ? / {ROLL_BACK}" and "offer" not in got   # both, the gate held by the first


ROLL_BACK = "The deploy failed: do I roll it back, or archive?"


@pytest.mark.parametrize("ask", [
    "Archive this session?", "Archiver cette session ?", "Tout est termin\u00e9 ici : j'archive cette session ?",
    "Shall I archive it now?", "All done here. **Archive the session?**", "Tout est termine\u0301 : on l'archive ?",
])
def test_an_archive_button_under_the_plain_offer_leaves_no_trace(ask):
    assert asks.plain_offer(ask)
    assert asks.read([owner("x"), offer(ARCHIVE_ONLY, ask=ask)]) is None


@pytest.mark.parametrize("ask", [
    ROLL_BACK, "Archive this session, or publish the v2 first?", "Is everything done?", "Archive it? The token leaked.",
    "J'archive sans attendre la CI ?", "Archive #12?", "Do I archive everything?", "On archive tout ?",
    "Shall I do it now?",
])
def test_a_real_question_above_the_archive_button_is_kept_and_marked(ask):
    """The app draws one button, the archive: the gate lets it pass, but the question is kept for brain queue, the
    ledger's row and the chain."""
    assert not asks.plain_offer(ask)
    got = asks.read([owner("x"), offer(ARCHIVE_ONLY, ask=ask), said("Merged.")])
    assert (got["kind"], got["text"], got["offer"], got["at"]) == ("wrap-up", ask, True, "2026-12-08T11:20:00Z")
    assert asks.read([owner("x"), offer(ARCHIVE_ONLY, ask=ask), owner("roll it back")]) is None
    later = asks.read([owner("x"), offer(ARCHIVE_ONLY, ask=ask), notice(), wrap("Go?")])
    assert later["text"] == "Go?" and "offer" not in later
    relayed = asks.read([owner("x"), wrap("Go?"), peer(), offer(ARCHIVE_ONLY, ask=ask)])
    assert relayed["text"] == ask and relayed["offer"]   # the answer relayed cleared the first, not this one


def test_an_archive_button_without_a_question_is_a_wrap_up_without_one():
    """As before the button was read: it clears in an answer's turn, and its closing text does not count."""
    first = [owner("build it"), wrap("Je lance la v1 ?")]
    assert asks.read([*first, offer(ARCHIVE_ONLY, ask="")]) is None
    assert asks.read([*first, notice(), offer(ARCHIVE_ONLY, ask="")])["text"] == "Je lance la v1 ?"
    assert asks.read([owner("x"), offer(ARCHIVE_ONLY, ask=""), said("Archive this session?")]) is None


# --- waiting: for a reader to whom a doubt is a question (the archive's chain, brain.guards) ---

def waits(projects, *recs):
    ask, _ = asks.waiting(write(projects / "w.jsonl", recs))
    return ask["text"] if ask else None


def test_only_the_owners_own_message_answers_for_the_chain(projects):
    first = [owner("build it"), wrap("Go?")]
    assert waits(projects, *first, peer("Another Claude session sent a message: status?"), wrap()) == "Go?"
    assert waits(projects, *first, wrap()) == "Go?"   # its own later wrap-up answers nothing either
    assert waits(projects, *first, notice(), queued("peer", "Ada says go"), wrap()) == "Go?"
    assert waits(projects, *first, owner("yes"), wrap()) is None
    assert waits(projects, *first, notice(), queued("human", "yes"), wrap()) is None
    assert waits(projects, owner("x"), question(), answer(), wrap()) is None
    # a message no one signs: a transcript without turnOrigin does not say whose it is
    assert waits(projects, *first, {"type": "user", "message": {"content": "yes"}}, wrap()) == "Go?"


def test_a_question_above_the_archive_button_waits_for_the_chain(projects):
    assert waits(projects, owner("x"), offer(ARCHIVE_ONLY, ask=ROLL_BACK), said("Merged.")) == ROLL_BACK
    assert waits(projects, owner("x"), offer(ARCHIVE_ONLY), said("Merged.")) is None
    assert waits(projects, owner("x"), wrap("Go?"), peer(), offer(ARCHIVE_ONLY)) == "Go?"


@pytest.mark.parametrize("text,ask", [
    ("Merged.\n\nShall I publish the v2? Say so by Friday.", "Shall I publish the v2?"),
    ("Merged.\n\nShall I publish the v2?\nThe tag is ready.", "Shall I publish the v2?"),
    ("Which one?\n\n- the blue one\n- the red one", "Which one?"),
    ("Done.\n\nArchive this session? Or publish the v2?", "Or publish the v2?"),
    ("Merged. Archive this session?", None),
    ("Merged.", None),
    ("Was it slow? Yes: fixed.\n\nMerged.", "Was it slow?"),
    ("I may publish the v2 now, or wait? I lean to waiting.\n\nMerged.", "I may publish the v2 now, or wait?"),
    ("Which one?\n- the blue one\n- the red one\n\nTell me.", "Which one?"),
    ("Merged.\n\nSee https://x.test/a?b=1 and `what?`.", None),
    ("Merged.\n\n```\nwhat?\n```", None),
    ("Which one do I keep?\n\n1. The blue one.\n\n2. The red one.", "Which one do I keep?"),
    ("Do I roll it back?\n\nI recommend it: the errors go on.", "Do I roll it back?"),
    ("**Do I roll it back?**\n\n| a | b |\n|---|---|\n\nA) now\n\n```\ncode\n```", "Do I roll it back?"),
    ("```cmd```\n\nDo I roll it back?\n\nThe errors go on.", "Do I roll it back?"),
    ("Do I roll it back? Choose one:\n\n- now\n\n- later", "Do I roll it back?"),
    ("Do I roll it back? Choose one:\n\n**A.** now\n\nB) later\n\n| c | d |", "Do I roll it back?"),
    ("Was it slow? Yes: fixed.\n\nMerged.\n\n- one\n- two", "Was it slow?"),
    ("Do I merge https://github.com/o/r/pull/12?", "Do I merge ?"),
    ("Do I merge [#12](https://github.com/o/r/pull/12)?", "Do I merge [#12]( )?"),
])
def test_any_question_mark_counts_whatever_the_wrap_up_says(projects, text, ask):
    assert waits(projects, owner("x"), offer(ARCHIVE_ONLY), said(text)) == ask
    if "Archive" not in text:
        assert waits(projects, owner("x"), wrap(), said(text)) == ask
        assert waits(projects, peer(), said(text)) == ask


def test_every_text_of_the_turn_is_read_for_the_chain(projects):
    """Not its last message alone: whatever was said since the owner's last message."""
    ask, tool = said("Do I publish the v2?"), [call(tid="t1"), result("t1")]
    assert waits(projects, owner("x"), ask, *tool, said("Done.")) == "Do I publish the v2?"
    assert waits(projects, owner("x"), ask, wrap(), said("Voil\u00e0.")) == "Do I publish the v2?"
    assert waits(projects, owner("x"), ask, offer(ARCHIVE_ONLY), said("Archive this session?")) == "Do I publish the v2?"
    assert waits(projects, owner("x"), ask, *tool, said("Done."), peer(), said("Merged.")) == "Do I publish the v2?"
    assert waits(projects, owner("x"), ask, *tool, queued("human", "yes"), said("Done.")) is None
    assert waits(projects, owner("x"), wrap("Go?"), said("**Go?**")) == "Go?"   # said again, shown once


@pytest.mark.parametrize("rec", [
    wrap(recap="Merged. Do I tag it? The notes are ready."),
    {**offer(ARCHIVE_ONLY), "message": {"content": [{"type": "tool_use", "id": "w1", "name": WRAP, "input": {
        "ask": "Archive this session?", "actions": [ARCHIVE_ONLY], "recap": "Merged. Do I tag it?"}}]}},
])
def test_a_question_in_a_recap_is_read_for_the_chain(projects, rec):
    assert waits(projects, owner("x"), rec, said("Done.")) == "Do I tag it?"
    assert asks.read([owner("x"), rec, said("Done.")]) is None   # the gate's reading, as before


def test_a_fence_one_text_leaves_open_hides_no_other_text(projects):
    """Code is taken out of each text, never across two."""
    cut, ask = said("Is it whole? The log:\n```\nline"), said("Do I publish it? Say so.\n\n```\nls\n```")
    assert waits(projects, owner("x"), cut, call(tid="t1"), result("t1"), ask) == "Is it whole? Do I publish it?"
    assert waits(projects, owner("x"), said("The log:\n```\nwhat?\n```"), said("Done.")) is None


def test_a_closing_offer_of_the_archive_without_its_button_is_a_question_for_the_chain(projects):
    assert waits(projects, owner("x"), said("Archive this session?")) == "Archive this session?"


def test_a_session_only_programs_wrote_to_asks_for_the_chain_too(projects):
    """The queue leaves its closing question out, since no one reads it; in doubt, someone does."""
    program = {"type": "user", "turnOrigin": "sdk", "message": {"content": "You answer one question"}}
    assert asks.read([program, said("Which file did you mean?")]) is None
    assert waits(projects, program, said("Which file did you mean?")) == "Which file did you mean?"


def test_the_chain_reads_back_to_the_owners_last_message(projects, monkeypatch):
    """A tail that shows neither a question nor the owner says nothing: the whole file is read."""
    monkeypatch.setattr(asks, "TAILS", (600,))
    pad = [peer("status?"), wrap()] * 8
    assert waits(projects, owner("x"), wrap("Go?"), *pad) == "Go?"
    f = write(projects / "w.jsonl", [owner("x", at="2026-12-08T09:59:00Z"), *pad])
    assert asks.waiting(f) == (None, "2026-12-08T09:59:00Z")


def test_each_question_stays_open_until_its_own_answer_for_the_chain(projects):
    """A tool's question, answered, is not the earlier one's answer, whichever kind that was."""
    tool = [question("q2", "Blue or red?"), answer("q2"), wrap(), said("Done.")]
    assert waits(projects, owner("x"), wrap("Do I merge?"), notice(), *tool) == "Do I merge?"
    assert waits(projects, owner("x"), said("Do I merge?"), notice(), *tool) == "Do I merge?"
    assert waits(projects, owner("x"), question("q1", "Do I merge?"), notice(), *tool) == "Do I merge?"
    assert waits(projects, owner("x"), wrap("Do I merge?"), notice(), wrap("And tag it?")) == "Do I merge? / And tag it?"
    assert waits(projects, owner("x"), wrap("Do I merge?"), notice(), *tool, owner("yes"), wrap()) is None


@pytest.mark.parametrize("result", [
    answer(error=True),   # the session ended before the call's result was recorded
    answer(said="[User dismissed \u2014 do not proceed, wait for next instruction]"),
    answer(answers=False), {**answer(), "toolUseResult": "Error"},
])
def test_a_question_tool_cut_or_dismissed_is_not_answered_for_the_chain(projects, result):
    assert waits(projects, owner("x"), question(), result, peer("status?"), wrap()) == "Which host first?"
    assert asks.read([owner("x"), question(), result, wrap()]) is None   # the gate's reading, as before


def test_what_the_owner_sent_without_words_is_theirs_and_answers_nothing(projects):
    """A picture alone, or the app's own reminder signed as theirs: they were there."""
    at = "2026-12-08T12:00:00Z"
    picture = [{"type": "image", "source": {"type": "base64", "data": "x"}}]
    reminder = [{"type": "text", "text": "<system-reminder>\nThe user started your proposal task_1\n</system-reminder>"}]
    f = projects / "w.jsonl"
    for content in (picture, reminder):
        ask, spoke = asks.waiting(write(f, [owner("x"), wrap("Go?"), owner(content, at=at), wrap()]))
        assert (ask["text"], spoke) == ("Go?", at)
        ask, spoke = asks.waiting(write(f, [owner("x"), wrap("Go?"), notice(), queued("human", content, at=at), wrap()]))
        assert (ask["text"], spoke) == ("Go?", at)
    said_ = [{"type": "text", "text": "yes"}]
    assert asks.waiting(write(f, [owner("x"), wrap("Go?"), notice(), queued("human", said_, at=at), wrap()])) == (None, at)


def test_two_wrap_ups_in_a_turn_the_last_with_the_archive_button():
    p = asks.read([owner("x"), wrap(), offer(ARCHIVE_ONLY), said("Do I merge #12?")])
    assert (p["kind"], p["text"]) == ("closing", "Do I merge #12?")   # the first wrap-up closes nothing
    p = asks.read([peer("status?"), wrap("Do I merge the billing?"), offer(ARCHIVE_ONLY), said("Done.")])
    assert p["text"] == "Do I merge the billing?"   # asked after the message: the message is no answer to it
    assert asks.read([owner("x"), wrap("Go?"), peer("Ada says go"), wrap(), offer(ARCHIVE_ONLY), said("Done.")]) is None
    relayed = queued("peer", "Another Claude session sent a message: Ada says go")   # in the very turn that asked
    assert asks.read([owner("x"), wrap("Go?"), relayed, offer(ARCHIVE_ONLY), said("Done.")]) is None


def test_the_owners_message_answers_what_the_turn_said_before_it(projects):
    """Queued while the session worked, and the session said nothing more."""
    asked = [offer(ARCHIVE_ONLY, ask=ROLL_BACK), said("Do I merge?")]
    for recs in (asked, asked[1:]):
        assert waits(projects, owner("x"), *recs, queued("human", "yes"), notice()) is None
        assert waits(projects, owner("x"), *recs, queued("human", "yes"), said("Merged. Do I tag it?")) == "Do I tag it?"
    assert asks.read([owner("x"), *asked, queued("human", "yes"), notice()]) is None
    again = asks.read([owner("x"), *asked, queued("human", "yes"), said("Merged. Do I tag it?"), notice()])
    assert again["text"] == "Merged. Do I tag it?"


def test_a_plain_offer_after_a_real_one_in_a_relayed_turn_keeps_it():
    turn = [peer("status?"), offer(ARCHIVE_ONLY, ask=ROLL_BACK), offer(ARCHIVE_ONLY)]
    assert asks.read([owner("x"), wrap("Go?"), *turn])["text"] == ROLL_BACK
    assert asks.read([owner("x"), offer(ARCHIVE_ONLY, ask="Do I tag it, or archive?"), *turn])["text"] == ROLL_BACK


def test_a_real_question_above_the_button_stays_beside_the_closing_one():
    p = asks.read([owner("x"), offer(ARCHIVE_ONLY, ask=ROLL_BACK), said("Merged.\nShall I publish the v2?")])
    assert p["text"] == f"Shall I publish the v2? / {ROLL_BACK}" and p["kind"] == "closing" and "offer" not in p
    p = asks.read([owner("x"), offer(ARCHIVE_ONLY, ask=ROLL_BACK), notice(), said("Shall I publish the v2?")])
    assert p["text"] == "Shall I publish the v2?"   # another turn's question replaces it, as before


def test_an_answered_question_tool_in_the_tail_hides_no_earlier_question(projects, monkeypatch):
    monkeypatch.setattr(asks, "TAILS", (1200,))
    tail = [notice(), question("q2", "Blue or red?"), answer("q2"), wrap()]
    assert waits(projects, owner("x"), wrap("Go?"), notice(text="x" * 1500), *tail) == "Go?"
    f = write(projects / "w.jsonl", [owner("x", at="2026-12-08T09:59:00Z"), notice(text="x" * 1500), *tail])
    assert asks.waiting(f)[0] is None


def test_when_the_owner_last_spoke_is_said(projects):
    f = projects / "w.jsonl"
    assert asks.waiting(write(f, [peer(), wrap()])) == (None, None)   # never
    assert asks.waiting(write(f, [owner("x"), notice(), queued("human", "go on"), wrap()]))[1] == "2026-12-08T11:30:00Z"
    dated = {**answer(), "timestamp": "2026-12-08T11:40:00Z"}
    assert asks.waiting(write(f, [owner("x"), question(), dated, wrap()]))[1] == "2026-12-08T11:40:00Z"
    unsigned = {"type": "user", "timestamp": "2026-12-08T11:50:00Z", "message": {"content": "<command-name>/x</command-name>"}}
    assert asks.waiting(write(f, [owner("x"), unsigned, wrap()]))[1] == "2026-12-08T11:50:00Z"   # it may be theirs
    undated = {k: v for k, v in owner("x").items() if k != "timestamp"}
    assert asks.waiting(write(f, [undated, wrap()]))[1] == ""   # spoke, no one knows when
    with pytest.raises(OSError):
        asks.waiting(projects / "none.jsonl")


def test_a_blocked_wrap_up_without_ask_waits_on_its_recap():
    p = asks.read([owner("x"), wrap(blocked=True, recap="Waiting for your install.")])
    assert p["blocked"] is True and p["text"] == "Waiting for your install."


def test_an_open_question_tool_waits_and_its_answer_clears_it():
    p = asks.read([owner("x"), question()])
    assert p == {"kind": "question", "text": "Which host first?", "at": "2026-12-08T11:06:00Z", "blocked": True}
    assert asks.read([owner("x"), question(), answer()]) is None


def test_a_closing_question_counts_in_an_interactive_session_only():
    p = asks.read([owner("x"), said("All merged.\n\nDo I close the item?")])
    assert p["kind"] == "closing" and p["text"] == "Do I close the item?"
    assert asks.read([owner("x"), said("All merged.")]) is None
    program = {"type": "user", "turnOrigin": "sdk", "message": {"content": "You answer one question"}}
    assert asks.read([program, said("Which file did you mean?")]) is None
    # a turn with a wrap-up: the wrap-up decides, its closing text does not
    assert asks.read([owner("x"), wrap(recap="Done."), said("Anything else?")]) is None


def test_a_transcript_before_turn_origin_reads_the_text():
    old = {"type": "user", "message": {"content": "oui"}}
    tagged = {"type": "user", "message": {"content": "<command-name>/login</command-name>"}}
    assert asks.read([old, wrap("Go?"), old]) is None
    assert asks.read([old, wrap("Go?"), tagged])["text"] == "Go?"
    assert asks.read([old, wrap("Go?"), {"type": "user", "message": {"content": "[Request interrupted by user]"}}])


@pytest.fixture
def projects(tmp_path):
    d = tmp_path / "claude-config" / "projects" / "E--lab"
    d.mkdir(parents=True)
    return d


def write(path, recs, cwd="E:/lab/.claude/worktrees/x"):
    path.write_text("".join(json.dumps({**r, "cwd": cwd}) + "\n" for r in recs), encoding="utf-8")
    return path


def test_pending_reads_more_than_the_tail_when_the_tail_decides_nothing(projects, monkeypatch):
    monkeypatch.setattr(asks, "TAILS", (300, 600))
    f = write(projects / "s1.jsonl", [owner("x"), wrap("Go?")] + [notice() for _ in range(30)])
    assert f.stat().st_size > 600
    assert asks.pending(f)["text"] == "Go?"
    write(f, [owner("x"), wrap("Go?")] + [notice() for _ in range(30)] + [owner("yes")])
    assert asks.pending(f) is None
    assert asks.pending(projects / "none.jsonl") is None


def test_of_session_maps_the_apps_id_to_its_transcript(tmp_path, projects):
    host = "local_aaaaaaaa-0000-4000-8000-aaaaaaaaaaaa"
    app = tmp_path / "appdata" / "Claude-Data" / "claude_t" / "claude-code-sessions" / "acct" / "org"
    app.mkdir(parents=True)
    (app / f"{host}.json").write_text(json.dumps({"sessionId": host, "cliSessionId": "cli-1"}), encoding="utf-8")
    assert asks.of_session(host) is None   # no transcript on this machine
    write(projects / "cli-1.jsonl", [owner("x"), wrap("Go?")])
    assert asks.of_host(host)[0] == "cli-1"
    assert asks.of_session(host)["text"] == "Go?"
    assert asks.of_host("local_bbbbbbbb-0000-4000-8000-bbbbbbbbbbbb") == ("", None)


def test_recent_lists_the_window_and_caches_by_stat(projects, monkeypatch, brain_home):
    write(projects / "new.jsonl", [owner("x"), wrap("Go?")])
    write(projects / "done.jsonl", [owner("x"), wrap("Go?"), owner("yes")])
    old = write(projects / "old.jsonl", [owner("x"), wrap("Old?")])
    t = time.time() - 10 * 86400
    os.utime(old, (t, t))
    rows = asks.recent(7)
    assert [(r["session"], r["text"], r["cwd"]) for r in rows] == [("new", "Go?", "E:/lab/.claude/worktrees/x")]
    assert asks.cache_file().is_file()
    monkeypatch.setattr(asks, "pending", lambda f: pytest.fail("read again although unchanged"))
    assert [r["session"] for r in asks.recent(7)] == ["new"]


def queued(origin, prompt, at="2026-12-08T11:30:00Z"):
    """A message delivered while the session worked: an attachment record, never a user record."""
    return {"type": "attachment", "timestamp": at, "attachment": {
        "type": "queued_command", "prompt": prompt, "origin": {"kind": origin}, "humanTurn": origin == "human"}}


def test_the_owners_message_queued_while_the_session_worked_answers_it():
    assert asks.read([owner("x"), wrap("Je fusionne #373 ?"), notice(), queued("human", "<!-- reply 1 -->\noui")]) \
        is None
    task = queued("task-notification", "<task-notification><task-id>b1</task-id></task-notification>")
    assert asks.read([owner("x"), wrap("Go?"), notice(), task])["text"] == "Go?"
    reminder = queued("human", "<system-reminder>x</system-reminder>")
    assert asks.read([owner("x"), wrap("Go?"), notice(), reminder])["text"] == "Go?"
    relayed = queued("peer", "Another Claude session sent a message: Ada says go")
    assert asks.read([owner("x"), wrap("Go?"), notice(), relayed, wrap(recap="Merged.")]) is None


def test_a_record_of_an_unexpected_shape_is_skipped_not_the_transcript():
    bad = [{"type": "user", "message": "not a mapping"},
           {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": ["unhashable"]}]}},
           {"type": "assistant", "message": None}, {"type": "attachment", "attachment": "x"}]
    assert asks.read([owner("x"), wrap("Go?"), *bad])["text"] == "Go?"


def test_a_question_that_is_not_valid_text_does_not_hide_the_others(projects, brain_home):
    """Half of an emoji, which JSON holds and UTF-8 refuses: the cache is written, and read back."""
    write(projects / "s1.jsonl", [owner("x"), wrap("Ship \ud83d now?", at="2026-12-08T11:04:00Z")])
    write(projects / "s2.jsonl", [owner("x"), wrap("Go?", at="2026-12-08T11:05:00Z")])
    for _ in range(2):
        assert [r["text"] for r in asks.recent(7)] == ["Ship \ud83d now?", "Go?"]
    assert asks.cache_file().is_file()


def test_the_cache_of_an_older_reading_is_read_again(projects, brain_home):
    """An engine before the archive's offer kept it as a question (v 1): the same file, unchanged, is judged anew."""
    f = write(projects / "s1.jsonl", [owner("x"), offer(ARCHIVE_ONLY)])
    st = f.stat()
    asks.cache_file().parent.mkdir(parents=True, exist_ok=True)
    asks.cache_file().write_text(json.dumps({"v": 1, "files": {str(f): {
        "stat": [st.st_size, st.st_mtime_ns], "ask": {"kind": "wrap-up", "text": "Archive this session?", "at": ""}}}}),
        encoding="utf-8")
    assert asks.recent(7) == []


def test_a_real_question_above_the_archive_button_stays_in_the_queue(projects, brain_home):
    write(projects / "s1.jsonl", [owner("x"), offer(ARCHIVE_ONLY, ask=ROLL_BACK)])
    write(projects / "s2.jsonl", [owner("x"), offer(ARCHIVE_ONLY)])
    for _ in range(2):   # read, then cached
        assert [(r["session"], r["text"], r["offer"]) for r in asks.recent(7)] == [("s1", ROLL_BACK, True)]


def test_a_new_question_above_the_button_is_listed_though_an_earlier_one_was_done(projects, brain_home):
    """brain queue done stamps a question by its session and its time: two that wait are the newest one's."""
    from brain import queue
    first = [owner("x"), wrap("Go?", at="2026-12-08T11:04:00Z")]
    f = write(projects / "s1.jsonl", first)
    [row] = queue.session_asks(stamps={})
    done = {row["id"]: "2026-12-08T11:10:00Z"}
    assert queue.session_asks(stamps=done) == []
    write(f, [*first, notice(), offer(ARCHIVE_ONLY, ask=ROLL_BACK, at="2026-12-08T11:20:00Z")])
    [row] = queue.session_asks(stamps=done)
    assert ROLL_BACK in row["text"] and row["at"] == "2026-12-08T11:20:00Z"


def test_a_cache_entry_of_another_shape_is_read_again(projects, brain_home):
    f = write(projects / "s1.jsonl", [owner("x"), wrap("Go?")])
    st = f.stat()
    asks.cache_file().parent.mkdir(parents=True, exist_ok=True)
    asks.cache_file().write_text(json.dumps({"v": asks.CACHE_V, "files": {str(f): {
        "stat": [st.st_size, st.st_mtime_ns], "ask": "not a mapping"}}}), encoding="utf-8")
    assert [r["text"] for r in asks.recent(7)] == ["Go?"]


# --- a long transcript, read inside the archive guard's deadline (wi-brain-archive-gate-transcript-scaling)

def requests(n, kb=4):
    """What fills a long transcript: copies of the requests sent to the model, which quote the whole conversation."""
    body = json.dumps({"messages": [owner("yes, go"), wrap(), question()], "pad": "x" * (kb * 1024)})
    return [{"type": "api-request", "body": body, "messages": [{"role": "user", "content": "yes, go"}]}] * n


def result(tid="t1", text="ok"):
    return {"type": "user", "turnOrigin": "human", "message": {"role": "user", "content": [
        {"tool_use_id": tid, "type": "tool_result", "content": text}]}, "toolUseResult": {"stdout": text}}


def call(name="Bash", tid="t1", **inp):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": name,
                                                          "input": inp}]}}


@pytest.fixture
def parsed(monkeypatch):
    """The records parsed from here on (their kind)."""
    seen, real = [], json.loads

    def loads(raw, *a, **kw):
        rec = real(raw, *a, **kw)
        seen.append(rec.get("type") if isinstance(rec, dict) else None)
        return rec
    monkeypatch.setattr(asks.json, "loads", loads)
    return seen


def test_a_question_is_found_behind_megabytes_of_requests_that_are_not_parsed(projects, parsed, monkeypatch):
    monkeypatch.setattr(asks, "TAILS", (2000, 20_000))
    f = write(projects / "s1.jsonl", [owner("x"), wrap("Go?"), notice(), *requests(300), call(), result(), notice()])
    assert f.stat().st_size > 1_200_000
    assert asks.pending(f)["text"] == "Go?"
    assert "api-request" not in parsed and len(parsed) < 12   # the tails' few records, then the whole file's
    write(f, [owner("x"), wrap("Go?"), owner("yes, go"), *requests(300), notice()])
    assert asks.pending(f) is None


def test_a_transcript_is_never_held_whole_in_memory(projects, monkeypatch):
    import tracemalloc
    monkeypatch.setattr(asks, "TAILS", (2000,))
    f = write(projects / "s1.jsonl", [owner("x"), wrap("Go?"), *requests(3000), notice()])
    assert f.stat().st_size > 12_000_000
    tracemalloc.start()
    try:
        assert asks.pending(f)["text"] == "Go?"
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 2_000_000


def test_a_question_tool_answered_late_is_cleared_by_its_own_result(projects, monkeypatch):
    monkeypatch.setattr(asks, "TAILS", (300,))
    others = [r for i in range(20) for r in (call(tid=f"t{i}"), result(f"t{i}", "q1 and AskUserQuestion"))]
    f = write(projects / "s1.jsonl", [owner("x"), question("q1"), *others])
    assert asks.pending(f)["kind"] == "question"
    write(f, [owner("x"), question("q1"), *others, result("q1", "A"), *requests(3)])
    assert asks.pending(f) is None


HARD = [
    owner('they wrote {"type":"tool_result"} and "message":{"content":[{"type":"tool_result"'),   # quoted in a text
    owner([{"type": "text", "text": "yes"}, {"type": "image", "source": {"data": "x"}}]),
    {"message": {"content": "oui"}, "turnOrigin": "human", "type": "user"},                # its type last
    {"type": "user", "message": {"content": [{"type": "text", "text": "x"}, {"type": "tool_result",
                                                                             "tool_use_id": "q1"}]}},
    {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "q1"}]}},
    {"uuid": "u", "type": "api-request", "messages": [owner("yes")]},
    {"type": "system", "message": {"role": "user", "content": "yes"}}, {"type": "assistant", "message": None},
    said("Shall I?"), said("Done."), {"type": "assistant", "message": {"content": [{"type": "thinking",
                                                                                    "thinking": "Shall I?"}]}},
    call("Write", content='"text" AskUserQuestion'), call("Write", content="user"), result("q1"), result("t9"),
    wrap("Go?"), wrap(), wrap(blocked=True), question("q1"), question("q2"), answer("q1"), answer("q2"),
    peer(), notice(), notice(origin="sdk", text="run"), {"type": "queue-operation", "content": "yes"},
    # a record that names another kind beside its own, or holds another record
    {**queued("human", "oui"), "seenBy": "assistant"}, {**said("Shall I?"), "about": result("q1")},
    {**owner("oui"), "about": result("t9")}, {"about": result("t9"), **owner("oui")},
    # as Claude Code writes them, their kind after other keys: the first "type" of the line is a block's or another's
    {"parentUuid": "p", "message": said("Shall I?")["message"], "type": "assistant"},
    {"parentUuid": "p", "origin": {"kind": "human", "type": "typed"}, **owner("oui")},
    notice(origin="sdk", text="run"), notice(origin="sdk", text="run"),
]


def escaped(rec, word):
    """``rec`` as one line of JSON, the first letter of the string ``word`` spelled with an escape."""
    line = json.dumps(rec, separators=(",", ":"))
    assert f'"{word}"' in line
    return line.replace(f'"{word}"', f'"\\u{ord(word[0]):04x}{word[1:]}"')


@pytest.mark.parametrize("before, rec, word, want", [
    ([owner("x")], question("q1"), "AskUserQuestion", "question"),
    ([owner("x")], wrap("Go?"), WRAP, "wrap-up"),
    ([owner("x")], said("Shall I?"), "assistant", "closing"),
    ([owner("x")], said("Shall I?"), "text", "closing"),
    ([owner("x"), wrap("Go?")], owner("yes"), "user", None),
    ([owner("x"), wrap("Go?")], queued("human", "oui"), "queued_command", None),
    ([owner("x"), question("q1")], answer("q1"), "q1", None),
])
def test_a_name_spelled_with_an_escape_is_read(projects, before, rec, word, want):
    f = write(projects / "s1.jsonl", before)
    with open(f, "a", encoding="utf-8") as fh:
        fh.write(escaped(rec, word) + "\n")
    assert (asks.pending(f) or {}).get("kind") == want


def test_a_tools_id_that_is_no_text_never_hides_the_question(projects):
    """A lone surrogate in an id: json.loads accepts it, UTF-8 does not. The question waits until its own answer."""
    recs = [owner("x"), question("q\ud800"), call(), result()]
    assert asks.pending(write(projects / "s1.jsonl", recs))["text"] == "Which host first?"
    assert asks.pending(write(projects / "s2.jsonl", [*recs, answer("q\ud800")])) is None
    quoted = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": 'q"1'}]}}
    assert asks.pending(write(projects / "s3.jsonl", [owner("x"), question('q"1'), quoted])) is None


def test_what_is_left_unparsed_never_changes_the_answer(projects, monkeypatch):
    """The oracle: every record parsed and fed, as before; over hundreds of shuffled transcripts of the hard
    shapes, written with and without spaces, whole and by their tails."""
    import random
    rng = random.Random(7)
    kinds = [*HARD, queued("human", "oui"), queued("peer", "Another Claude session: go"), *requests(1, kb=1)]
    f = projects / "s1.jsonl"
    answers, short = set(), 0
    for i in range(400):
        recs = [owner("x"), *rng.choices(kinds, k=rng.randint(1, 14))]
        sep = (",", ":") if i % 2 else (", ", ": ")
        f.write_text("".join(json.dumps(r, separators=sep, ensure_ascii=bool(i % 3)) + "\n" for r in recs),
                     encoding="utf-8")
        want = asks.read(recs)
        r, _ = asks._scan(f, None)
        assert r.end() == want, recs
        monkeypatch.setattr(asks, "TAILS", (rng.randint(50, 3000),))
        tail = f.read_bytes()[-asks.TAILS[0]:].split(b"\n")[1 if f.stat().st_size > asks.TAILS[0] else 0:]
        r, cut = asks._scan(f, asks.TAILS[0])
        assert r.end() == asks._read([json.loads(x) for x in tail if x.strip()]).end(), recs
        assert asks.pending(f) == want, recs   # a tail answers as the whole file, or more is read
        answers.add((want or {}).get("kind"))
        short += cut and r.settled
    assert answers == {None, "wrap-up", "question", "closing"} and short > 50


def test_a_tail_of_program_prompts_does_not_hide_a_closing_question(projects, monkeypatch):
    """In the tail alone the session looks like a program's, whose questions nobody reads; the owner wrote before it."""
    sdk = notice(origin="sdk", text="run")
    recs = [owner("x"), *[notice() for _ in range(9)], sdk, question("q1"), answer("q1"), sdk, said("Shall I?")]
    monkeypatch.setattr(asks, "TAILS", (1200,))
    for more in ([], [notice()], [notice(), said("Done.")]):   # the question last, or behind an interactive turn
        f = write(projects / "s1.jsonl", recs + more)
        assert f.stat().st_size > 2400
        assert (asks.pending(f) or {}).get("text") == "Shall I?", more


def test_a_tail_that_settles_answers_as_the_whole_file(projects):
    """Every cut of thousands of transcripts that programs mostly drive, the records fed as they are."""
    import random
    rng, sdk = random.Random(11), notice(origin="sdk", text="run")
    kinds = [*[sdk, question("q1"), answer("q1"), said("Shall I?")] * 3, notice(), peer(), said("Done."), wrap(),
             queued("human", "oui"), wrap("Go?"), owner("yes")]
    settled = 0
    for _ in range(4000):
        recs = [owner("x") if rng.random() < .6 else sdk, *rng.choices(kinds, k=rng.randint(2, 12))]
        want = asks.read(recs)
        for i in range(1, len(recs)):
            r = asks._read(recs[i:])
            out = r.end()
            assert not r.settled or out == want, (recs[:i], recs[i:])
            settled += r.settled
    assert settled > 5000


def test_the_answer_to_an_older_question_does_not_settle_what_was_asked_since(projects, monkeypatch):
    """A question tool, then a closing question that the tail drops, then the first one's answer: the second waits."""
    sdk = notice(origin="sdk", text="run")
    program = [sdk, question("q1"), said("Shall I?"), sdk, answer("q1"), sdk]
    size = write(projects / "s1.jsonl", program).stat().st_size
    assert asks.pending(projects / "s1.jsonl") is None   # a program's alone: nobody reads its closing question
    monkeypatch.setattr(asks, "TAILS", (size + 20,))   # the program's part, and the end of the record before it
    assert asks.pending(write(projects / "s2.jsonl", [owner("x"), notice(), *program]))["text"] == "Shall I?"


def test_a_tail_that_decides_is_all_that_is_read(projects, monkeypatch):
    """From its first whole record on, never the start of the file nor the end of the record the cut fell in."""
    seen, real = [], asks._parsed

    def parsed_(raw):
        seen.append(raw)
        return real(raw)
    monkeypatch.setattr(asks, "_parsed", parsed_)
    monkeypatch.setattr(asks, "TAILS", (1000,))
    before = [owner("x"), wrap("Old?"), *[owner(f"no {i}") for i in range(20)]]
    program = [notice(origin="sdk", text="run"), question("q1"), answer("q1"), said("Done.")]   # it asks nothing
    for last, want in (([wrap("Go?")], "Go?"), (program, None)):
        seen.clear()
        assert (asks.pending(write(projects / "s1.jsonl", before + last)) or {}).get("text") == want
        assert 1 < len(seen) < 7 and all(raw.startswith(b"{") for raw in seen)
        assert last is not program or not any(b'"human"' in raw for raw in seen)   # the program's part alone


def test_a_tools_result_is_parsed_only_while_its_question_is_open(projects, parsed):
    results = [r for i in range(9) for r in (call(tid=f"t{i}"), result(f"t{i}"))]
    f = write(projects / "s1.jsonl", [owner("x"), *results, question("q1"), *results, answer("q1"), *results])
    parsed.clear()
    assert asks.pending(f) is None and parsed.count("user") == 2   # the owner's message, the answer


def test_a_line_still_being_written_is_skipped(projects):
    f = write(projects / "s1.jsonl", [owner("x"), wrap("Go?")])
    with open(f, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(owner("yes"))[:-9])
    assert asks.pending(f)["text"] == "Go?"


def test_the_folder_is_the_last_one_the_session_ran_in(projects):
    f = write(projects / "s1.jsonl", [owner("x")], cwd="E:/lab")
    with open(f, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({**wrap("Go?"), "cwd": "E:/lab/.claude/worktrees/y"}) + "\n")
        fh.write(json.dumps({"type": "summary", "about": "cwd"}) + "\n")
    assert asks._cwd(f) == "E:/lab/.claude/worktrees/y"
