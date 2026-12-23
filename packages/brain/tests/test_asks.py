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
]


def test_what_is_left_unparsed_never_changes_the_answer(projects, monkeypatch):
    """The oracle: every record parsed and fed, as before; over hundreds of shuffled transcripts of the hard
    shapes, written with and without spaces, whole and by their tails."""
    import random
    rng = random.Random(7)
    kinds = [*HARD, queued("human", "oui"), queued("peer", "Another Claude session: go"), *requests(1, kb=1)]
    f = projects / "s1.jsonl"
    answers = set()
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
        whole = asks._read([json.loads(x) for x in tail if x.strip()])
        out = whole.end()
        assert asks.pending(f) == (out if whole.decided else want)
        answers.add((want or {}).get("kind"))
    assert answers == {None, "wrap-up", "question", "closing"}
