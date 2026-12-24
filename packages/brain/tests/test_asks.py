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


def answer(tid="q1"):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": "A"}]}}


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
    """The app's mark (its one action is archive), never its words."""
    assert asks.read([owner("build it"), offer(ARCHIVE_ONLY), said("Archive this session?")]) is None
    assert asks.read([owner("build it"), offer({**ARCHIVE_ONLY, "label": "Archive"}, ask="All done: shall I?")]) is None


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
    """It asks nothing and answers nothing: whoever started its turn, an earlier question goes on waiting."""
    first = [owner("build it"), wrap("Je lance la v1 ?")]
    assert asks.read([*first, notice(), offer(ARCHIVE_ONLY)])["text"] == "Je lance la v1 ?"
    assert asks.read([*first, peer(), offer(ARCHIVE_ONLY)])["text"] == "Je lance la v1 ?"
    assert asks.read([*first, offer(ARCHIVE_ONLY)])["text"] == "Je lance la v1 ?"
    assert asks.read([*first, owner("oui"), offer(ARCHIVE_ONLY)]) is None
    assert asks.read([*first, peer(), wrap()]) is None   # a wrap-up without a question: an answer relayed, as before
    assert asks.read([owner("x"), question(), notice(), offer(ARCHIVE_ONLY)])["kind"] == "question"


def test_an_earlier_question_is_found_behind_an_offer_of_the_archive(projects, monkeypatch):
    """The offer settles nothing: more of the file than its tail is read."""
    monkeypatch.setattr(asks, "TAILS", (600,))
    f = write(projects / "s1.jsonl", [owner("build it"), wrap("Je lance la v1 ?"), peer("x" * 900), offer(ARCHIVE_ONLY)])
    assert asks.pending(f)["text"] == "Je lance la v1 ?"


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
    monkeypatch.setattr(asks, "TAILS", (800,))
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
