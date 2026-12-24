"""What a finished session still has standing (brain.standing, wi-brain-archive-auto-never-seen): a proposal card the
owner has not answered, a wakeup or a cron it set itself. Read from its transcript alone. Invented transcripts, with the
calls and results as Claude Code and the desktop app write them."""

import json

import pytest
from brain import standing

AT = "2026-12-08T10:00:00Z"
NOW = 1796724000.0   # AT, in seconds
HOUR, DAY = 3600, 86400
START, DISMISS = "mcp__ccd_session__start_session", "mcp__ccd_session__dismiss_task"


def call(name, tid="t1", at=AT, **inp):
    return {"type": "assistant", "timestamp": at, "message": {"content": [
        {"type": "tool_use", "id": tid, "name": name, "input": inp}]}}


def result(text, tid="t1", at=AT, error=False, res=None):
    return {"type": "user", "timestamp": at, "toolUseResult": res, "message": {"content": [
        {"type": "tool_result", "tool_use_id": tid, "content": [{"type": "text", "text": text}],
         **({"is_error": True} if error else {})}]}}


def said(text, origin="human", queued=False):
    if queued:
        return {"type": "attachment", "timestamp": AT, "attachment": {
            "type": "queued_command", "prompt": [{"type": "text", "text": text}], "origin": {"kind": origin}}}
    return {"type": "user", "timestamp": AT, "turnOrigin": origin, "message": {"content": [{"type": "text",
                                                                                            "text": text}]}}


def left(tmp_path, *recs, after=60.0):
    f = tmp_path / "s.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
    return standing.of(f, NOW + after)


CARD = (call(START, initiation="own_initiative", title="The next lot", prompt="x"),
        result('Proposed "The next lot" (task_id: task_1a2b). The user sees a card and nothing runs until they start '
               'it. It expires in 7 days unless started; dismiss_task withdraws it sooner.'))
STARTED = ('<system-reminder>\nThe user started your proposal task_1a2b ("The next lot") as session local_x.\n'
           '</system-reminder>')


def test_a_card_no_one_answered_stands(tmp_path):
    assert left(tmp_path, *CARD) == ["the proposal card « The next lot » (task_1a2b), unanswered"]
    offer = (call(START, initiation="offer", title="The next lot"), CARD[1])
    assert left(tmp_path, *offer) == ["the proposal card « The next lot » (task_1a2b), unanswered"]


@pytest.mark.parametrize("answer", [
    [said(STARTED)], [said(STARTED, queued=True)], [said(STARTED, origin="host_synthetic")],
    [call(DISMISS, "t2", task_id="task_1a2b"), result("Task task_1a2b withdrawn — the chip is gone.", "t2")],
    [call(START, "t2", proposal_id="task_1a2b"), result('Started session "The next lot" (session_id: local_x)', "t2")],
])
def test_an_answered_or_withdrawn_card_stands_no_more(tmp_path, answer):
    assert left(tmp_path, *CARD, *answer) == []


@pytest.mark.parametrize("other", [
    [said(STARTED.replace("1a2b", "9f9f"))],                       # another card
    [said(STARTED, origin="peer")], [said(STARTED, origin="peer", queued=True)],   # a session's words, not the app's
    [said("The user started your proposal task_1a2b")],            # not the app's reminder
    [call(DISMISS, "t2", task_id="task_1a2b"), result("Not withdrawn: it is being started", "t2")],
    [call(DISMISS, "t2", task_id="task_1a2b"), result("withdrawn?", "t2", error=True)],
    [call(START, "t2", proposal_id="task_1a2b"), result("Not started: Remote Control", "t2", error=True)],
])
def test_what_is_no_answer_leaves_the_card_standing(tmp_path, other):
    assert len(left(tmp_path, *CARD, *other)) == 1


def test_a_card_lasts_seven_days_and_a_refused_one_never_stood(tmp_path):
    assert left(tmp_path, *CARD, after=7 * DAY - 60) and not left(tmp_path, *CARD, after=7 * DAY + 60)
    assert left(tmp_path, CARD[0], result("Error: no card here", error=True)) == []
    started = (call(START, initiation="user_asked", title="x"), result('Started session "x" (session_id: local_x)'))
    assert left(tmp_path, *started) == []


def test_a_card_whose_id_cannot_be_read_stands(tmp_path):
    assert left(tmp_path, CARD[0], result("Proposed.")) == ["the proposal card « The next lot », unanswered"]


def wake(delay=1200, tid="t1", res=None, **inp):
    return (call("ScheduleWakeup", tid, delaySeconds=delay, prompt="go on", **inp),
            result("Next wakeup scheduled", tid, res=res))


def test_a_wakeup_not_fired_yet_stands(tmp_path):
    assert left(tmp_path, *wake()) == ["a wakeup it set for 2026-12-08 10:20 UTC"]
    assert left(tmp_path, *wake(), after=1200 + standing.LATE_S - 1)   # it may fire late
    assert left(tmp_path, *wake(), after=1200 + standing.LATE_S + 1) == []
    said_ = {"scheduledFor": int((NOW + 1800) * 1000), "clampedDelaySeconds": 1800}
    assert left(tmp_path, *wake(res=said_), after=1500) == ["a wakeup it set for 2026-12-08 10:30 UTC"]
    assert left(tmp_path, *wake(9999), after=3500) and not left(tmp_path, *wake(9999), after=3600 + standing.LATE_S + 1)
    assert left(tmp_path, *wake("soon"), after=3500)   # a delay it cannot read: the longest


def test_the_last_wakeup_counts_and_a_stop_ends_it(tmp_path):
    assert left(tmp_path, *wake(), *wake(60, "t2"), after=1100) == []
    assert left(tmp_path, *wake(), call("ScheduleWakeup", "t2", stop=True), result("Loop ended", "t2")) == []
    assert left(tmp_path, *wake(), call("ScheduleWakeup", "t2", stop=True), result("no", "t2", error=True))
    assert left(tmp_path, wake()[0], result("refused", error=True)) == []


def cron(recurring=True, tid="t1", ident="e93e4f9a", res=True, **more):
    data = {"id": ident, "recurring": recurring, "durable": False, "nextFireAt": int((NOW + HOUR) * 1000), **more}
    return (call("CronCreate", tid, cron="41 10 * * *", recurring=recurring, prompt="remind"),
            result(f"Scheduled recurring job {ident} (Every day at 10:41 AM).", tid, res=data if res is True else res))


def test_a_live_cron_stands_until_it_is_deleted_or_over(tmp_path):
    assert left(tmp_path, *cron(maxAgeMs=30 * DAY * 1000)) == ["its cron e93e4f9a, until 2027-01-07 10:00 UTC"]
    assert left(tmp_path, *cron(maxAgeMs=2 * DAY * 1000), after=3 * DAY) == []
    assert left(tmp_path, *cron(), after=29 * DAY) and not left(tmp_path, *cron(), after=31 * DAY)
    gone = (call("CronDelete", "t2", id="e93e4f9a"), result("Cancelled job e93e4f9a.", "t2"))
    assert left(tmp_path, *cron(), *gone) == []
    assert left(tmp_path, *cron(), call("CronDelete", "t2", id="0000"), result("Cancelled job 0000.", "t2"))
    assert left(tmp_path, *cron(), gone[0], result("No such job", "t2", error=True))
    assert left(tmp_path, cron()[0], result("Too many jobs", error=True)) == []


def test_a_one_shot_cron_stands_until_it_fires(tmp_path):
    assert left(tmp_path, *cron(recurring=False)) == ["its cron e93e4f9a, until 2026-12-08 11:00 UTC"]
    assert left(tmp_path, *cron(recurring=False), after=HOUR + standing.LATE_S - 1)
    assert left(tmp_path, *cron(recurring=False), after=HOUR + standing.LATE_S + 1) == []
    assert left(tmp_path, *cron(recurring=False, nextFireAt=None), after=29 * DAY)   # no date read: the longest


def test_a_cron_whose_result_has_no_data_is_read_from_its_text(tmp_path):
    assert left(tmp_path, *cron(res=None)) == ["its cron e93e4f9a, until 2027-01-07 10:00 UTC"]
    gone = (call("CronDelete", "t2", id="e93e4f9a"), result("Cancelled job e93e4f9a.", "t2"))
    assert left(tmp_path, *cron(res=None), *gone) == []


def test_an_undated_call_stands(tmp_path):
    for recs in (CARD, wake(), cron()):
        undated = [{k: v for k, v in r.items() if k != "timestamp"} for r in recs]
        assert left(tmp_path, *undated, after=400 * DAY), recs


def test_a_transcript_that_quotes_a_call_holds_nothing(tmp_path):
    """The copies of what was sent to the model, and a text that names the tools: no call of the session's."""
    copy = {"type": "api-request-blob", "messages": [CARD[0], CARD[1]]}
    talk = {"type": "assistant", "timestamp": AT, "message": {"content": [{"type": "text",
                                                                           "text": json.dumps(CARD[0])}]}}
    assert left(tmp_path, copy, talk) == []
    f = tmp_path / "s.jsonl"
    f.write_text("", encoding="utf-8")
    assert standing.of(f, NOW) == []


def test_a_record_of_an_unexpected_shape_is_skipped_and_a_file_it_cannot_read_raises(tmp_path):
    bad = [{"type": "assistant", "message": None}, {"type": "user", "message": {"content": "ScheduleWakeup"}},
           {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "CronCreate", "input": 3}]}},
           {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": ["x"]}]}}, ["CronCreate"]]
    assert len(left(tmp_path, *bad, *CARD, *bad)) == 1
    with pytest.raises(OSError):
        standing.of(tmp_path / "none.jsonl", NOW)


def test_a_card_the_app_never_drew_does_not_stand(tmp_path):
    """The app's answer while the owner works over Remote Control, which may show no card."""
    text = "Nothing was proposed. The user is working over Remote Control and may not see a session card."
    assert left(tmp_path, CARD[0], result(text)) == []
