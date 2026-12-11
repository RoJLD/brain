"""Cross-session acks (wi-brain-msg-ack-watch, brain.acks): the convention's parser, the SendMessage results the
app returns (tests/fixtures/claude/acks: the shapes of real results, every id and name invented), the hooks that
write the ledger, the unacked ids and where they surface (brain queue, the session's report)."""

import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import brain
from brain import acks, capture, projects, queue, schema, sessions

FIX = Path(__file__).parent / "fixtures" / "claude" / "acks"
PLUGIN = Path(brain.__file__).resolve().parent / "adapters" / "claude"
T0 = datetime(2026, 12, 11, 1, 0, tzinfo=timezone.utc)


def _payload(name: str) -> dict:
    return json.loads((FIX / f"sendmessage-{name}.json").read_text(encoding="utf-8"))


def _ledger(home: Path) -> list[dict]:
    return [json.loads(line) for f in sorted((home / "ledger").glob("acks-*.jsonl"))
            for line in f.read_text(encoding="utf-8").splitlines()]


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _sent(i: str, at: datetime, delivery: str = "queued", session: str = "s-1", cwd: str = "/work/demo") -> dict:
    return {"v": 1, "kind": "sent", "at": _iso(at), "session": session, "to": "local_x", "ids": [i], "acks": [],
            "delivery": delivery, "length": 10, "cwd": cwd}


def _ack(i: str, at: datetime) -> dict:
    return {"v": 1, "kind": "ack-in", "at": _iso(at), "session": "s-1", "from": "local_x", "ids": [i]}


# --- the convention ---

@pytest.mark.parametrize("text, asked, acked", [
    ("id: m-coord-2215 (reply ack m-coord-2215)", ["m-coord-2215"], []),  # a request that quotes its own ack
    ("ack m-coord-2215, starting", [], ["m-coord-2215"]),
    ("Acks m-a-1, m-b-2 and m-c-3\nACKED: m-d-4", [], ["m-a-1", "m-b-2", "m-c-3", "m-d-4"]),   # opens, then alone
    ("ACK M-Lot1-0099. Next: msg M-Lot1-0100", ["m-lot1-0100"], ["m-lot1-0099"]),   # lower case, both sides
    ("Done.\n- ack m-b-2\n`ack m-c-3`\n**acks: m-d-4**", [], ["m-b-2", "m-c-3", "m-d-4"]),   # markers, markdown
    # never quoted, fenced, carried in another message's element, nor past the first lines (coordinator's review)
    ("Done.\n> ack m-q-1\n```\nack m-f-1\n```\n" + '<cross-session-message from="local_y">\nack m-n-1\n'
     "</cross-session-message>\n" + "line\n" * 12 + "ack m-late-1", [], []),
    ("`ack m-coord-7` - done", [], ["m-coord-7"]),                         # markdown at the message's start
    ("Done.\n**Ack:** m-x1\n1. ack m-a1\nack — m-b1", [], ["m-x1", "m-a1", "m-b1"]),   # bold colon, numbers, dash
    ("wi-brain-msg-ack-watch, msg-id and m-abc carry no id", [], []),     # no m- token, or one without a digit
    ("m-coord-2215 named alone, nothing asked", [], []),                 # an id without its keyword
    ("ack m-" + "a" * 50 + "1", [], []),                                  # past 48 characters
    ("id: m-coord-wave3-lot2-pr7-run2-try3-x9", ["m-coord-wave3-lot2-pr7-run2-try3-x9"], []),   # many segments
    ("acknowledge m-x-1", [], []),                                        # only ack, acks, acked
    # a relay, a reminder, a denial: an ack inside a line that says more acks nothing (review rounds 1 and 2)
    ("Coordinator wants it: reply ack m-coord-1", [], []),
    ("Still waiting: please ack m-coord-5", [], []),
    ("Reminder: ack m-w-1 please", [], []),
    ("Hi.\nStill waiting? Ack m-coord-8 please.", [], []),
    ("no ack m-a-1 yet; I have not acked m-a-1, waiting for ack m-a-1", [], []),
    # an id both asked and acked is what its first occurrence makes it (review rounds 1 and 2)
    ("ack m-coord-1 (your id: m-coord-1), starting", [], ["m-coord-1"]),
    ("Please review PR #3. id: m-coord-1. Reply: ack m-coord-1", ["m-coord-1"], []),
    ("id: m-coord-3\nack m-coord-3", ["m-coord-3"], []),
    ("Task X. id: m-coord-7. Ack m-coord-7 when read.", ["m-coord-7"], []),
])
def test_the_convention(text, asked, acked):
    assert acks.requests(text) == asked
    assert acks.acks_in(text) == acked


def test_a_long_run_of_spaces_parses_at_once():
    """Review round 3: a hook never stalls on a message of 20 000 spaces after « ack » or « id »."""
    import time
    t = time.perf_counter()
    for text in ("ack" + " " * 20000, "id" + " " * 20000 + "x", "\n".join(["ack m-x-1 " + " " * 5000] * 4)):
        acks._parse(text)
    assert time.perf_counter() - t < 1.0


def test_ids_are_kept_once_and_bounded():
    text = " ".join(f"id: m-x-{n} id: m-x-{n}" for n in range(30))
    assert acks.requests(text) == [f"m-x-{n}" for n in range(acks.MAX_IDS)]


# --- the app's results ---

@pytest.mark.parametrize("name, state, app", [
    ("delivered", "delivered", "00000000-0000-4000-8000-0000000000c1"),
    ("queued", "queued", "00000000-0000-4000-8000-0000000000c2"),
    ("undelivered", "undelivered", "00000000-0000-4000-8000-0000000000c3"),
    ("bridge", "accepted", "msg_0000demo01"),       # a Remote Control bridge: accepted, delivery not confirmed
    ("failed", "failed", ""),                       # a hook timeout: no delivery state
    ("unreachable", "failed", ""),                  # no agent of that name
])
def test_delivery_of_each_real_shaped_result(name, state, app):
    assert acks.delivery(_payload(name)["tool_response"]) == (state, app)


@pytest.mark.parametrize("response", [None, "a string", [], {"display": "no success key"}])
def test_a_result_that_is_not_one_is_unknown(response):
    assert acks.delivery(response) == ("unknown", "")


# --- the hooks ---

def test_the_post_tool_use_hook_writes_a_sent_line_never_the_text(brain_home, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_HOST_SESSION_ID", "local_00000000-0000-4000-8000-0000000000b2")
    p = _payload("queued")
    assert capture.main(["post-tool-use"], stdin=io.StringIO(json.dumps(p))) == 0
    [line] = _ledger(brain_home)
    assert line["kind"] == "sent" and line["ids"] == ["m-lot1-0100"] and line["acks"] == []
    assert line["delivery"] == "queued" and line["app_msg"] == "00000000-0000-4000-8000-0000000000c2"
    assert line["to"] == p["tool_input"]["to"] and line["session"] == p["session_id"] and line["cwd"] == "/work/demo"
    assert line["host_id"] == "local_00000000-0000-4000-8000-0000000000b2"
    assert line["length"] == len(p["tool_input"]["message"])
    raw = (brain_home / "ledger").joinpath(f"acks-{line['at'][:7]}.jsonl").read_text(encoding="utf-8")
    assert "PR #12" not in raw and "Report: lot 1" not in raw          # metadata only: no text, no summary
    assert schema.validate("ack", line) == ([], [])                    # strict: the writer's keys are the schema's


def test_a_send_with_no_id_is_recorded_and_another_tool_or_no_recipient_is_not(brain_home):
    p = _payload("delivered")
    p["tool_input"]["message"] = "ack m-lot2-0001. A plain note"
    for payload in (p, {**p, "tool_name": "Bash"}, {**p, "tool_input": {"message": "no recipient"}}):
        capture.main(["post-tool-use"], stdin=io.StringIO(json.dumps(payload)))
    [line] = _ledger(brain_home)
    assert line["ids"] == [] and line["acks"] == ["m-lot2-0001"] and line["delivery"] == "delivered"


def test_the_hooks_json_runs_the_capture_on_sendmessage():
    post = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]["PostToolUse"]
    [m] = [m for m in post if m.get("matcher") == "^SendMessage$"]
    [h] = m["hooks"]
    assert h["command"].endswith('capture.sh" post-tool-use') and h.get("async") is True


def _stop(transcript: Path) -> None:
    payload = {"session_id": "0b8c9d2e-1111-4a2b-9c3d-000000000001", "transcript_path": str(transcript)}
    assert capture.main(["stop"], stdin=io.BytesIO(json.dumps(payload).encode())) == 0


def test_the_stop_hook_writes_the_acks_of_peer_messages_once(brain_home, tmp_path):
    transcript = tmp_path / "t.jsonl"
    transcript.write_bytes((FIX / "peer-messages.jsonl").read_bytes())
    _stop(transcript)
    got = [(r["from"], r["ids"], r["at"]) for r in _ledger(brain_home)]
    assert got == [
        ("local_00000000-0000-4000-8000-0000000000b2", ["m-lot1-0100"], "2026-12-11T01:05:00Z"),
        # two messages in one record (origin.members): the first acks two ids and asks its own; the second acks none
        ("local_00000000-0000-4000-8000-0000000000b2", ["m-lot1-0101", "m-lot1-0102"], "2026-12-11T01:06:00Z"),
        ("bridge:session_0000demo", ["m-lot1-0104"], "2026-12-11T01:07:00Z"),   # no origin: the element's text
    ]   # the owner's own prompts (« ack m-lot1-0105 », a quoted element acking m-lot1-0106) are no peer messages
    for r in _ledger(brain_home):
        assert schema.validate("ack", r) == ([], [])
    (brain_home / "sessions").joinpath("0b8c9d2e-1111-4a2b-9c3d-000000000001.state.json").unlink()
    _stop(transcript)   # the transcript read again from its start: nothing written twice
    assert len(_ledger(brain_home)) == 3


# --- unacked ---

def test_an_id_surfaces_past_the_delay_and_an_ack_clears_it():
    lines = [_sent("m-a-1", T0)]
    assert acks.unacked(lines, now=T0 + timedelta(minutes=29), delay=30, done={}) == []
    [row] = acks.unacked(lines, now=T0 + timedelta(minutes=31), delay=30, done={})
    assert (row["id"], row["why"], row["minutes"], row["delivery"]) == ("m-a-1", "unacked", 31, "queued")
    assert acks.text(row) == "m-a-1 to local_x (queued, 31 min): unacked"
    assert acks.unacked(lines + [_ack("m-a-1", T0 + timedelta(minutes=40))], now=T0 + timedelta(hours=2),
                        delay=30, done={}) == []


def test_an_ack_counts_from_the_recipient_only_when_both_are_app_ids():
    """A reminder relayed by a third session (review round 1) clears nothing; over a bridge or to a name nothing can
    be matched, so any ack counts."""
    later = T0 + timedelta(hours=1)
    third = {**_ack("m-a-1", T0 + timedelta(minutes=5)), "from": "local_y"}
    assert [r["id"] for r in acks.unacked([{**_sent("m-a-1", T0), "to": "local_x"}, third], now=later, delay=30,
                                          done={})] == ["m-a-1"]
    for to in ("bridge:session_demo", "coordinator-demo"):
        assert acks.unacked([{**_sent("m-a-1", T0), "to": to}, third], now=later, delay=30, done={}) == []
    assert acks.from_recipient("local_x", "local_x") and not acks.from_recipient("local_x", "local_y")
    assert acks.from_recipient("local_x", "bridge:session_demo") and acks.from_recipient("name", "local_y")


def test_each_sender_is_watched_a_quote_is_not_and_its_own_ack_never_counts():
    """Review rounds 2 and 3: a reply that quotes « id: m-x » of a message sent to it asks nothing and takes nothing
    over; an id another session reuses is watched for it too, never hidden; the sender's own reminder that reaches
    this machine as a peer message clears nothing, even to a name."""
    later = T0 + timedelta(hours=1)
    to_w = {**_sent("m-a-1", T0), "host_id": "local_me", "to": "local_w"}
    quote = {**_sent("m-a-1", T0 + timedelta(minutes=10), session="s-2"), "host_id": "local_w", "to": "local_me"}
    [row] = acks.unacked([to_w, quote], now=later, delay=30, done={})
    assert (row["session"], row["at"]) == ("s-1", "2026-12-11T01:00:00Z")
    reuse = {**_sent("m-a-1", T0 + timedelta(minutes=40), "undelivered", session="s-3"), "host_id": "local_z",
             "to": "local_q"}
    got = acks.unacked([to_w, _ack("m-a-1", T0 + timedelta(minutes=5)) | {"from": "local_w"}, reuse], now=later,
                       delay=30, done={})
    assert [(r["session"], r["why"]) for r in got] == [("s-3", "not delivered")]   # the first acked, the reuse not
    mine = {**to_w, "to": "Lot 1 (demo)"}
    resend = {**mine, "at": "2026-12-11T01:20:00Z"}   # the same session sends it again: it counts from there
    assert [r["at"] for r in acks.unacked([mine, resend], now=later, delay=30, done={})] == ["2026-12-11T01:20:00Z"]
    own = {**_ack("m-a-1", T0 + timedelta(minutes=5)), "from": "local_me"}
    assert len(acks.unacked([mine, own], now=later, delay=30, done={})) == 1
    other = {**own, "from": "bridge:session_demo"}
    assert acks.unacked([mine, other], now=later, delay=30, done={}) == []


def test_one_id_sent_to_two_sessions_waits_for_both_acks():
    """Coordinator's review: one id sent to B then C, only C acks: B's missing ack stays listed."""
    to_b = {**_sent("m-a-1", T0), "to": "local_b"}
    to_c = {**_sent("m-a-1", T0 + timedelta(minutes=1)), "to": "local_c"}
    ack_c = {**_ack("m-a-1", T0 + timedelta(minutes=2)), "from": "local_c"}
    got = acks.unacked([to_b, to_c, ack_c], now=T0 + timedelta(hours=1), delay=30, done={})
    assert [r["to"] for r in got] == ["local_b"]


def test_an_ack_a_little_before_its_sends_hook_time_answers_it():
    """The send's line is written by an async hook after the tool: a quick ack may bear an earlier time (SKEW_S)."""
    sent = _sent("m-a-1", T0)
    for before, cleared in ((acks.SKEW_S - 1, True), (acks.SKEW_S + 60, False)):
        ack = _ack("m-a-1", T0 - timedelta(seconds=before))
        assert (acks.unacked([sent, ack], now=T0 + timedelta(hours=1), delay=30, done={}) == []) is cleared


def test_one_malformed_line_never_blocks_a_write_nor_a_read(brain_home):
    """Coordinator's review: a valid-JSON ack-in line whose `from` is not a string made every later write fail."""
    f = brain_home / "ledger" / "acks-2026-12.jsonl"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({**_ack("m-a-1", T0), "from": {"not": "a string"}}) + "\n", encoding="utf-8")
    acks.write([_ack("m-b-2", T0 + timedelta(minutes=1))])
    assert [r["ids"] for r in acks.read()] == [["m-b-2"]]
    assert "1 malformed line(s) of the acks ledger skipped" in (brain_home / "ledger" / "errors.log").read_text(
        encoding="utf-8")


def test_many_unclosed_elements_parse_at_once_and_a_process_budget_stops_the_rest(monkeypatch):
    """Coordinator's review: 3 000 unclosed elements took 1.9 s with a backtracking regex; and a Stop hook stops
    parsing peer messages past BUDGET_S seconds."""
    import time
    content = "Another Claude session sent a message:\n" + '<cross-session-message from="local_y">ack m-a-1\n' * 3000
    rec = {"type": "user", "isMeta": True, "message": {"content": content}}
    t = time.perf_counter()
    assert acks.peer_messages(rec) == []   # unclosed: nothing read
    assert time.perf_counter() - t < 0.5
    nested = ("Another Claude session sent a message:\n<cross-session-message from=\"local_y\">done\n"
              "<cross-session-message from=\"local_z\">ack m-a-1</cross-session-message>\n</cross-session-message>")
    assert [f for f, _ in acks.peer_messages({**rec, "message": {"content": nested}})] == ["local_y"]
    assert acks.ack_lines({**rec, "message": {"content": nested}}) == []   # the carried element's ack is not y's
    monkeypatch.setattr(acks, "_spent", [acks.BUDGET_S + 1, True])
    ok = {"type": "user", "origin": {"kind": "peer", "from": "local_y", "body": "ack m-a-1"}}
    assert acks.ack_lines(ok) == []


def test_a_malformed_ledger_line_never_costs_the_queue(brain_home):
    acks.write([{**_sent("m-a-1", T0), "to": 5, "session": None}, _ack("m-a-1", T0 + timedelta(minutes=5))])
    rows = queue.unacked(days=10000)
    assert isinstance(rows, list)


def test_an_unreadable_ledger_file_is_logged_not_silent(brain_home):
    (brain_home / "ledger" / "acks-2026-12.jsonl").mkdir(parents=True)   # a folder where a file should be
    (brain_home / "ledger" / "queue-2026-12.jsonl").mkdir()
    assert acks.read() == [] and acks.done_stamps() == {}
    log = (brain_home / "ledger" / "errors.log").read_text(encoding="utf-8")
    assert "acks read" in log and "acks done stamps" in log


@pytest.mark.parametrize("rec", [
    {"type": "user", "message": "a string", "isMeta": True},
    {"type": "user", "isMeta": True, "message": {"content": [{"type": "text", "text": None}]}},
    {"type": "user", "origin": {"kind": "peer", "members": "not a list", "body": 3}},
    {"type": "assistant", "message": {"content": "ack m-a-1"}},
])
def test_a_malformed_record_yields_nothing(rec):
    assert acks.ack_lines(rec) == []


def test_a_send_not_delivered_surfaces_at_once():
    for state in acks.NOT_DELIVERED:
        [row] = acks.unacked([_sent("m-a-1", T0, state)], now=T0 + timedelta(minutes=1), delay=30, done={})
        assert row["why"] == "not delivered"
    assert acks.unacked([_sent("m-a-1", T0, "a-new-word")], now=T0 + timedelta(minutes=1), delay=30, done={}) == []


def test_a_resend_counts_from_itself_and_a_done_stamp_until_then():
    lines = [_sent("m-a-1", T0), _ack("m-a-1", T0 + timedelta(minutes=5)), _sent("m-a-1", T0 + timedelta(hours=1))]
    now = T0 + timedelta(hours=2)
    assert [r["at"] for r in acks.unacked(lines, now=now, delay=30, done={})] == ["2026-12-11T02:00:00Z"]
    stamp = {"ack-m-a-1": "2026-12-11T02:30:00Z"}
    assert acks.unacked(lines, now=now, delay=30, done=stamp) == []
    lines.append(_sent("m-a-1", T0 + timedelta(hours=3)))
    assert len(acks.unacked(lines, now=T0 + timedelta(hours=4), delay=30, done=stamp)) == 1


def test_the_window_and_the_session_filter():
    lines = [_sent("m-old-1", T0 - timedelta(days=8)), _sent("m-a-1", T0), _sent("m-b-2", T0, session="s-2")]
    now = T0 + timedelta(hours=1)
    assert [r["id"] for r in acks.unacked(lines, now=now, delay=30, done={})] == ["m-a-1", "m-b-2"]
    assert [r["id"] for r in acks.unacked(lines, now=now, delay=30, done={}, session="s-2")] == ["m-b-2"]


@pytest.mark.parametrize("value, want", [(45, 45), (1, 1), (10080, 10080), (0, 30), (10081, 30), (True, 30),
                                         ("45", 30), (None, 30)])
def test_the_delay_from_config(value, want):
    assert acks.minutes({"coordination": {"ack_minutes": value}}) == want
    assert acks.minutes({}) == acks.minutes({"coordination": "x"}) == 30


def test_the_config_schema_holds_the_key():
    errors, unknown = schema.validate("config", {"v": 1, "coordination": {"ack_minutes": 45}}, mode=schema.READ)
    assert not [e for e in errors if "ack_minutes" in e] and not unknown
    errors, _ = schema.validate("config", {"v": 1, "coordination": {"ack_minutes": 0}}, mode=schema.READ)
    assert any("ack_minutes" in e for e in errors)


def test_the_ledger_round_trip_skips_a_higher_v_and_reads_done_stamps(brain_home):
    acks.write([_sent("m-a-1", T0), {**_sent("m-b-2", T0), "v": 2}])
    assert [r["ids"] for r in acks.read()] == [["m-a-1"]]
    queue.done(brain_home, "ack-m-a-1", at="2026-12-11T01:40:00Z")
    assert acks.done_stamps() == {"ack-m-a-1": "2026-12-11T01:40:00Z"}
    assert acks.unacked(now=T0 + timedelta(hours=1), delay=30) == []


# --- where they surface ---

def _scanned(rows):
    return {"denials": [], "guards": [], "asks": [], "unacked": rows}


def test_brain_queue_lists_them_under_the_senders_project_and_the_rest_outside(store):
    root = store.parents[1]
    p = projects.for_root(root)
    inside = acks.unacked([_sent("m-in-1", T0, cwd=str(root / "sub"))], now=T0 + timedelta(hours=1), delay=30,
                          done={})
    outside = acks.unacked([_sent("m-out-2", T0, cwd="/elsewhere")], now=T0 + timedelta(hours=1), delay=30, done={})
    data = queue.build(p, today=T0.date(), with_graph=False, scanned=_scanned(inside + outside),
                       placer=queue.Placer([p]))
    assert [r["id"] for r in data["unacked"]] == ["m-in-1"]
    text = "\n".join(queue.render(data))
    assert "unacked messages (1" in text and "ack-m-in-1 to local_x (queued, 60 min): unacked" in text
    groups = queue.collect([p], today=T0.date(), with_graph=False, scanned=_scanned(inside + outside))
    assert [(g["project"], [r["id"] for r in g["unacked"]]) for g in groups] == [(p.name, ["m-in-1"]),
                                                                                (queue.OUTSIDE, ["m-out-2"])]
    assert "ack-m-out-2" in "\n".join(queue.render(groups[1]))


def test_brain_queue_without_one_says_nothing_and_caps_the_list():
    assert queue.unacked_lines([]) == []
    rows = acks.unacked([_sent(f"m-a-{n}", T0) for n in range(10)], now=T0 + timedelta(hours=1), delay=30, done={})
    lines = queue.unacked_lines(rows)
    assert len(lines) == 1 + queue.UNACKED_ROWS + 1 and lines[-1].endswith("2 more: brain queue --json")


def test_the_session_report_names_its_own():
    rep = sessions.build_report("s-1", [], {}, {}, unacked=["m-a-1 to local_x (queued, 45 min): unacked"] * 4)
    assert len(rep["unacked"]) == 4
    assert "    unacked: m-a-1 to local_x (queued, 45 min): unacked; " in "\n".join(sessions.report_lines(rep))
    assert sessions.report_lines(rep)[-1].endswith("; and 1 more")
    assert "unacked" not in sessions.build_report("s-1", [], {}, {})


def test_the_stop_hook_puts_the_sessions_unacked_in_its_report(brain_home, tmp_path):
    sid = "0b8c9d2e-1111-4a2b-9c3d-000000000001"
    acks.write([_sent("m-mine-1", datetime.now(timezone.utc) - timedelta(hours=1), session=sid),
                _sent("m-other-2", datetime.now(timezone.utc) - timedelta(hours=1), session="s-2")])
    [row] = capture._unacked(sid)
    assert row.startswith("m-mine-1 to local_x (queued, ") and row.endswith(" min): unacked")
