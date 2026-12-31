"""wi-brain-outbox: the sealed local outbox: what could not leave is queued under an idempotency key, replayed by the
alerts pass with exponential backoff and jitter, given up past its tries or its age; a notification whose channels
are down is no longer lost."""

import io
import json
import urllib.error
from datetime import datetime, timedelta, timezone

import pytest
from brain import alerts, net, notify, outbox, paths, projects, quiet
from test_notify import ENV, LEVELS, _cfg, _msg

NOW = datetime(2026, 11, 2, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def ceiling(monkeypatch):
    monkeypatch.setattr(net, "_random", lambda: 1.0)   # the jitter's ceiling: the waits are known
    monkeypatch.setattr(net, "_sleep", lambda s: None)
    monkeypatch.setenv(net.SWITCH, "off")              # the transports' retries stay, the breaker is not tested here


def ok(payload):
    return "done"


def down(payload):
    raise ConnectionRefusedError("refused")


def test_put_is_idempotent_and_drop_removes(tmp_path):
    k = outbox.key_of("demo", "error", "same text")
    assert k == outbox.key_of("demo", "error", "same text") != outbox.key_of("demo", "error", "other")
    assert outbox.put("notify", k, {"a": 1}, "refused", now=NOW) == ""
    assert outbox.put("notify", k, {"a": 2}, "refused", now=NOW) == ""
    rows = outbox.pending()
    assert list(rows) == [k] and rows[k]["payload"] == {"a": 1} and rows[k]["tries"] == 0
    assert outbox.path().name == "queue.json" and outbox.path().parent.name == "outbox"
    assert outbox.drop(k) and not outbox.drop(k) and outbox.pending() == {}


def test_replay_waits_with_backoff_then_sends_and_forgets(tmp_path):
    k = outbox.key_of("x")
    outbox.put("notify", k, {"n": 1}, now=NOW)
    assert outbox.replay({"notify": ok}, now=NOW) == []          # not due yet: the first wait
    t = NOW + timedelta(seconds=outbox.BASE_S)
    lines = outbox.replay({"notify": down}, now=t)
    assert "not sent (refused)" in lines[0]
    e = outbox.pending()[k]
    assert e["tries"] == 1
    assert e["next"] == (t + timedelta(seconds=outbox.BASE_S * 2)).strftime("%Y-%m-%dT%H:%M:%SZ")   # doubled
    t2 = t + timedelta(seconds=outbox.BASE_S * 2)
    assert outbox.replay({"other": ok}, now=t2) == []            # a kind without its handler waits untouched
    lines = outbox.replay({"notify": ok}, now=t2)
    assert lines[0].startswith(f"outbox: sent notify {k}") and outbox.pending() == {}


def test_wait_is_capped():
    assert outbox.wait(30) == outbox.CAP_S


def test_given_up_past_its_tries_or_its_age(tmp_path):
    outbox.put("notify", "a", {}, now=NOW)
    late = NOW + outbox.MAX_AGE + timedelta(hours=1)
    lines = outbox.replay({"notify": down}, now=late)
    assert lines[0].startswith("outbox: gave up notify a after 1 tries") and outbox.pending() == {}


def test_dry_run_changes_nothing(tmp_path):
    outbox.put("notify", "a", {}, now=NOW)
    t = NOW + timedelta(days=1)
    assert outbox.replay({"notify": down}, now=t, dry_run=True)[0].startswith("outbox: would send notify a")
    assert outbox.pending()["a"]["tries"] == 0


def test_a_newer_brains_outbox_is_left_alone(tmp_path):
    outbox.path().parent.mkdir(parents=True)
    outbox.path().write_text(json.dumps({"v": 99}), encoding="utf-8")
    assert outbox.put("notify", "a", {}, now=NOW).startswith("outbox: not kept")


class Flaky:
    """ntfy down (a refused connection) until ``up`` is set; every POST recorded."""

    def __init__(self):
        self.up, self.posts = False, []

    def post(self, url, payload, headers, timeout):
        if not self.up:
            raise urllib.error.URLError(ConnectionRefusedError("refused"))
        self.posts.append(payload)
        return 200, b"{}"


@pytest.fixture
def flaky(monkeypatch):
    f = Flaky()
    monkeypatch.setattr(notify, "_post_json", f.post)
    monkeypatch.delenv("BRAIN_NOTIFY", raising=False)
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    return f


ONLY_NTFY = """\
    levels:
      error: [ntfy]
"""


def test_a_failed_notification_is_queued_then_replayed_once(tmp_path, monkeypatch, flaky):
    cfg = _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    res = notify.send(cfg, _msg(title="Missed pass", key="k1"), now=NOW)
    assert res.status == "failed" and res.queued
    assert any("queued in the outbox" in ln for ln in res.lines())
    [(k, e)] = outbox.pending().items()
    assert e["kind"] == "notify" and e["payload"]["project"] == "demo" and e["payload"]["title"] == "Missed pass"
    # the same notification failing again keeps one entry
    notify.send(cfg, _msg(title="Missed pass", key="k1"), now=NOW + timedelta(minutes=1))
    assert list(outbox.pending()) == [k]
    flaky.up = True
    reg = {"demo": projects.get("demo")}
    lines = notify.replay(reg, now=NOW + timedelta(hours=1))
    assert lines and lines[0].startswith("outbox: sent notify") and outbox.pending() == {}
    assert [p["title"] for p in flaky.posts] == ["[demo error] Missed pass"]
    assert notify.replay(reg, now=NOW + timedelta(hours=2)) == []


def test_a_fresh_delivery_drops_the_queued_copy(tmp_path, monkeypatch, flaky):
    cfg = _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    notify.send(cfg, _msg(key="k1"), now=NOW)
    assert outbox.pending()
    flaky.up = True
    assert notify.send(cfg, _msg(key="k1"), now=NOW + timedelta(minutes=1)).status == "delivered"
    assert outbox.pending() == {}


def test_a_refusal_is_not_queued(tmp_path, monkeypatch):
    """An HTTP 401 is the service's answer (a wrong token): sending it again would not help."""
    def refuse(url, payload, headers, timeout):
        raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, io.BytesIO(b"{}"))
    monkeypatch.setattr(notify, "_post_json", refuse)
    monkeypatch.delenv("BRAIN_NOTIFY", raising=False)
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    cfg = _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    res = notify.send(cfg, _msg(), now=NOW)
    assert res.status == "failed" and not res.queued and outbox.pending() == {}


def test_the_alerts_pass_replays_the_outbox(tmp_path, monkeypatch, flaky):
    cfg = _cfg(tmp_path, monkeypatch, LEVELS)
    notify.send(cfg, _msg("info", body="resolved: the pass", key="k9"), only=["ntfy"], now=NOW)
    assert outbox.pending()
    flaky.up = True
    lines = alerts.notify_pass({"projects": []}, {"demo": projects.get("demo")}, now=NOW + timedelta(hours=1))
    assert any(ln.startswith("outbox: sent notify") for ln in lines) and outbox.pending() == {}
    assert flaky.posts and flaky.posts[0]["message"].startswith("resolved: the pass")


# --- the review's findings ---

def test_given_up_past_its_tries(tmp_path):
    outbox.put("notify", "a", {}, now=NOW)
    t = NOW
    for _ in range(outbox.MAX_TRIES):
        t += timedelta(seconds=outbox.CAP_S)
        lines = outbox.replay({"notify": down}, now=t)
    assert lines[0].startswith(f"outbox: gave up notify a after {outbox.MAX_TRIES} tries") and outbox.pending() == {}


def test_what_may_have_been_delivered_is_not_queued(tmp_path, monkeypatch):
    """A timeout or a reset may have delivered the message: the outbox never sends it twice. A skipped call (its
    breaker open) surely was not."""
    def post(exc):
        def f(url, payload, headers, timeout):
            raise exc
        return f
    monkeypatch.delenv("BRAIN_NOTIFY", raising=False)
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    cfg = _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    for exc in (urllib.error.URLError(TimeoutError("timed out")), ConnectionResetError("reset"),
                urllib.error.HTTPError("u", 502, "bad gateway", {}, io.BytesIO(b"{}"))):
        monkeypatch.setattr(notify, "_post_json", post(exc))
        res = notify.send(cfg, _msg(), now=NOW)
        assert res.status == "failed" and not res.queued
    assert outbox.pending() == {}
    monkeypatch.setattr(notify, "_post_json", post(net.Unavailable("http:ntfy.sh", "http:ntfy.sh unavailable")))
    assert notify.send(cfg, _msg(), now=NOW).queued


def test_sends_switched_off_leave_the_outbox_as_it_is(tmp_path, monkeypatch, flaky):
    cfg = _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    notify.send(cfg, _msg(key="k1"), now=NOW)
    flaky.up = True
    reg = {"demo": projects.get("demo")}
    for switch in ("dry-run", "off"):
        monkeypatch.setenv("BRAIN_NOTIFY", switch)
        assert notify.replay(reg, now=NOW + timedelta(hours=1)) == []
        [e] = outbox.pending().values()
        assert e["tries"] == 0
    assert flaky.posts == []


def test_a_newer_brains_outbox_is_not_replayed(tmp_path):
    outbox.path().parent.mkdir(parents=True)
    outbox.path().write_text(json.dumps({"v": 99, "a": {"kind": "notify", "payload": {}, "at": "2026-11-01T00:00:00Z",
                                                         "tries": 0, "next": "2026-11-01T00:00:00Z"}}),
                             encoding="utf-8")
    sent = []
    lines = outbox.replay({"notify": lambda p: sent.append(p) or "ok"}, now=NOW)
    assert sent == [] and lines[0].startswith("outbox: not replayed")


def test_another_projects_entry_waits_for_its_own_pass(tmp_path, monkeypatch, flaky):
    cfg = _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    notify.send(cfg, _msg(key="k1"), now=NOW)
    for i in range(outbox.MAX_TRIES + 2):
        assert notify.replay({}, now=NOW + timedelta(days=1, hours=i)) == []
    [e] = outbox.pending().values()
    assert e["tries"] == 0


def test_a_forced_send_stays_forced_when_replayed(tmp_path, monkeypatch, flaky):
    cfg = _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    flaky.up = True
    assert notify.send(cfg, _msg(key="k1"), now=NOW).status == "delivered"
    flaky.up = False
    assert notify.send(cfg, _msg(key="k1", body="again"), force=True, now=NOW + timedelta(minutes=1)).queued
    flaky.up = True
    lines = notify.replay({"demo": projects.get("demo")}, now=NOW + timedelta(minutes=10))
    assert lines[0].startswith("outbox: sent notify") and lines[0].endswith("(delivered)")
    assert [p["message"].split("\n")[0] for p in flaky.posts] == ["the pass of 12:00 was missed", "again"]


def test_a_newer_message_of_the_same_key_replaces_the_queued_one(tmp_path, monkeypatch, flaky):
    """A resolved message queued while ntfy was down is not sent after its alert reopened."""
    cfg = _cfg(tmp_path, monkeypatch, LEVELS)
    notify.send(cfg, _msg("info", body="resolved: the pass", key="k9"), only=["ntfy"], now=NOW)
    assert outbox.pending()
    flaky.up = True
    notify.send(cfg, _msg("error", body="the pass again", key="k9"), queue=False, now=NOW + timedelta(hours=1))
    assert outbox.pending() == {}


def test_a_call_queued_during_a_replay_is_kept(tmp_path):
    outbox.put("notify", "a", {}, now=NOW)

    def meanwhile(payload):
        outbox.put("notify", "b", {}, now=NOW)   # another command queues while this pass sends
        return "ok"
    outbox.replay({"notify": meanwhile}, now=NOW + timedelta(days=1))
    assert list(outbox.pending()) == ["b"]


def test_the_alerts_pass_does_not_queue_an_open_alert(tmp_path, monkeypatch, flaky):
    """The pass sends a failed open alert again itself: the outbox would send it twice."""
    _cfg(tmp_path, monkeypatch, LEVELS)
    data = {"projects": [{"project": "demo", "found": True, "alerts": [
        {"key": "a1", "level": "error", "message": "the pass of 12:00 was missed", "source": "watchdog"}]}]}
    lines = alerts.notify_pass(data, {"demo": projects.get("demo")}, now=NOW)
    assert any("a1" in ln for ln in lines) and outbox.pending() == {}


# --- a pointer: a blocking question about a rule or a note names no project, and is sent again all the same ---

DIARY = {"id": "ddr-2026-01-02-demo-diary", "title": "Read the diary", "question": "page 12", "blocking": True,
         "options": [{"label": "yes"}, {"label": "no"}], "links": {"notes": ["note-diary"]}}
OTHER = "  notify: {levels: {error: [telegram]}}\n"   # another project of the pass, with a route of its own


@pytest.mark.parametrize("ask, says", [(notify.decision, "brain decision batch"), (notify.queued, "brain queue")])
def test_a_pointer_that_failed_is_sent_again_by_the_asking_project_s_pass(tmp_path, monkeypatch, flaky, ask, says):
    """wi-brain-pointer-message-never-sent: queued with an empty project, it was in no pass's scope, for good."""
    _cfg(tmp_path, monkeypatch, ONLY_NTFY, other=OTHER)
    demo, late = projects.get("demo"), datetime.now(timezone.utc) + timedelta(hours=1)
    assert any("queued in the outbox" in ln for ln in ask(demo, DIARY))
    assert notify.replay({"other": projects.get("other")}, now=late) == []   # another project's pass leaves it
    [e] = outbox.pending().values()
    assert e["tries"] == 0
    flaky.up = True
    (line,) = notify.replay({"other": projects.get("other"), "demo": demo}, now=late)
    assert line.startswith("outbox: sent notify") and outbox.pending() == {}
    (post,) = flaky.posts
    sent = json.dumps(post)
    assert "topic" in post   # demo's own route, ntfy, not the other's
    assert "waits for you" in sent and says in sent
    assert not any(x in sent.lower() for x in ("diary", "page 12", "demo"))   # it still says nothing of its subject


def test_a_pointer_kept_before_its_project_was_leaves_through_the_first_route_of_the_pass(tmp_path, monkeypatch, flaky):
    _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    old = notify.Message("", "error", notify.POINTER[1], notify.POINTER[0], "", DIARY["id"], host="")
    outbox.put("notify", "old", notify._fields(old, None), now=NOW)
    flaky.up = True
    late, reg = NOW + timedelta(hours=1), projects.load()
    assert notify.replay({"other": reg["other"]}, now=late) == [] and outbox.pending()   # it has no channel
    assert notify.replay({"other": reg["other"], "demo": reg["demo"]}, now=late)[0].startswith("outbox: sent notify old")
    assert [p["title"] for p in flaky.posts] == ["[error] Decision waiting"] and outbox.pending() == {}


def test_a_pointer_replayed_during_a_quiet_is_held_for_the_project_that_asked(tmp_path, monkeypatch, flaky):
    _cfg(tmp_path, monkeypatch, ONLY_NTFY, other=OTHER)
    demo, late = projects.get("demo"), datetime.now(timezone.utc) + timedelta(hours=1)
    notify.decision(demo, DIARY)
    quiet.start(timedelta(hours=2))
    assert notify.replay({"demo": demo}, now=late)[0].endswith("(held)") and outbox.pending() == {}
    assert [(r["project"], r["via"]) for r in quiet.held()] == [("", "demo")]


def test_two_projects_pointers_with_the_same_id_both_wait(tmp_path, monkeypatch, flaky):
    """An id is a project's own: the second pointer does not replace the first one, another project's."""
    _cfg(tmp_path, monkeypatch, ONLY_NTFY, other="  notify: {levels: {error: [ntfy]}}\n")
    for name in ("demo", "other"):
        notify.decision(projects.get(name), DIARY)
    assert sorted(e["payload"]["via"] for e in outbox.pending().values()) == ["demo", "other"]


def test_an_ordinary_message_is_kept_without_the_key_via(tmp_path, monkeypatch, flaky):
    """The outbox's and the quiet's lines stay as an engine before ``via`` wrote and reads them; a pointer has it."""
    cfg = _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    assert notify.send(cfg, _msg(key="k1")).queued
    notify.decision(projects.get("demo"), DIARY)
    quiet.start(timedelta(hours=2))
    notify.send(cfg, _msg(key="k2"))
    notify.decision(projects.get("demo"), DIARY)
    for kept in ([e["payload"] for e in outbox.pending().values()], quiet.held()):
        ordinary, pointer = sorted(kept, key=lambda r: r["project"], reverse=True)
        assert ordinary["project"] == "demo" and "via" not in ordinary
        assert pointer["project"] == "" and pointer["via"] == "demo"


def test_a_removed_project_s_pointer_leaves_by_no_other_project_s_route(tmp_path, monkeypatch, flaky):
    """Its carrier is nobody, not the first project with a channel: that one is for a pointer that names none."""
    _cfg(tmp_path, monkeypatch, ONLY_NTFY, other="  notify: {levels: {error: [ntfy]}}\n")
    left, late = {"other": projects.get("other")}, datetime.now(timezone.utc) + timedelta(hours=3)
    assert notify.carrier(left, "demo", "error") is None and notify.carrier(left, "", "error") is left["other"]
    notify.decision(projects.get("demo"), DIARY)
    quiet.start(timedelta(hours=2))
    notify.decision(projects.get("demo"), DIARY)
    flaky.up = True
    notify.replay(left, now=late)
    (line,) = quiet.release(left, now=late, env=ENV)
    assert "kept" in line and flaky.posts == []
    assert len(outbox.pending()) == 1 and [r["via"] for r in quiet.held()] == ["demo"]


def test_a_pointer_that_never_leaves_is_given_up_and_said(tmp_path, monkeypatch, flaky):
    _cfg(tmp_path, monkeypatch, ONLY_NTFY, other=OTHER)
    demo, t = projects.get("demo"), datetime.now(timezone.utc)
    notify.decision(demo, DIARY)
    for _ in range(outbox.MAX_TRIES):
        t += timedelta(seconds=outbox.CAP_S)
        lines = notify.replay({"demo": demo}, now=t)
    assert lines and lines[0].startswith("outbox: gave up notify") and outbox.pending() == {}


# --- a project that left the registry (wi-brain-notify-outbox-unknown-project) ---

def _registry_of(tmp_path, text):
    (tmp_path / "brain" / "projects.yaml").write_text(text, encoding="utf-8")


def _demo_as(tmp_path, monkeypatch, entry):
    """A message of ``demo`` in the outbox, then the registry where ``entry`` stands for demo; the pass of what is
    left of it."""
    cfg = _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    kept = (tmp_path / "brain" / "projects.yaml").read_text(encoding="utf-8")
    assert notify.send(cfg, _msg(title="Missed pass", key="k1"), now=NOW).queued
    _registry_of(tmp_path, entry + kept.partition("other:")[1] + kept.partition("other:")[2])
    return kept


def test_a_message_whose_project_left_the_registry_is_given_up_and_said(tmp_path, monkeypatch, flaky):
    _demo_as(tmp_path, monkeypatch, "")
    flaky.up, t = True, NOW
    for n in range(outbox.MAX_TRIES):
        t += timedelta(seconds=outbox.CAP_S)
        (line,) = notify.replay(projects.load(), now=t)
        assert "'demo'" in line and "registry" in line
        assert n == outbox.MAX_TRIES - 1 or "not sent" in line and "next try" in line
    assert line.startswith("outbox: gave up notify") and outbox.pending() == {} and flaky.posts == []


def test_the_pass_of_one_project_counts_no_try_for_another_registered_one(tmp_path, monkeypatch, flaky):
    _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    notify.send(notify.config(projects.get("demo")), _msg(key="k1"), now=NOW)
    for hours in (1, 24, 24 * 30):
        assert notify.replay({"other": projects.get("other")}, now=NOW + timedelta(hours=hours)) == []
    assert [e["tries"] for e in outbox.pending().values()] == [0]


@pytest.mark.parametrize("broken", ["demo: [", ""])
def test_a_registry_that_does_not_load_or_is_not_there_gives_nothing_up(tmp_path, monkeypatch, flaky, broken):
    """A file being edited, a checkout moved: it says nothing of the project."""
    _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    other = projects.get("other")
    notify.send(notify.config(projects.get("demo")), _msg(key="k1"), now=NOW)
    _registry_of(tmp_path, broken)
    for i in range(outbox.MAX_TRIES + 2):
        assert notify.replay({"other": other}, now=NOW + timedelta(days=1, hours=i)) == []
    assert [e["tries"] for e in outbox.pending().values()] == [0]


def test_a_project_that_comes_back_sends_what_waited(tmp_path, monkeypatch, flaky):
    kept = _demo_as(tmp_path, monkeypatch, "")
    flaky.up = True
    assert "not sent" in notify.replay(projects.load(), now=NOW + timedelta(hours=1))[0]
    _registry_of(tmp_path, kept)
    assert notify.replay(projects.load(), now=NOW + timedelta(hours=9))[0].startswith("outbox: sent notify")
    assert [p["title"] for p in flaky.posts] == ["[demo error] Missed pass"]


LAB = "    channels:\n      ntfy: {type: ntfy, server: https://ntfy.sh, topic_env: T_TOPIC}\n" + ONLY_NTFY


@pytest.mark.parametrize("gone", ["", "demo: {title: Demo, status: merged, lineage: [{merged_into: lab, at: "
                                      "2026-11-01, adr: adr-x}]}\n"])
def test_a_renamed_or_merged_project_s_message_leaves_under_its_new_id(tmp_path, monkeypatch, flaky, gone):
    alias = "" if gone else "  aliases: [demo]\n"
    _demo_as(tmp_path, monkeypatch, f"{gone}lab:\n  root: ../lab\n{alias}  notify:\n{LAB}")
    flaky.up, reg = True, projects.load()
    assert notify.replay({"other": reg["other"]}, now=NOW + timedelta(hours=1)) == []   # lab's pass sends it
    assert [e["tries"] for e in outbox.pending().values()] == [0]
    assert notify.replay(reg, now=NOW + timedelta(hours=1))[0].startswith("outbox: sent notify")
    assert [p["title"] for p in flaky.posts] == ["[lab error] Missed pass"] and outbox.pending() == {}


@pytest.mark.parametrize("queued, sent, leaves", [(0, 30, False), (30, 0, True)])
def test_a_resolved_message_of_the_old_id_does_not_follow_a_newer_one_of_the_new(tmp_path, monkeypatch, flaky, queued,
                                                                                 sent, leaves):
    """The alert is open again under the new id: the last word said it was closed."""
    _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    demo = notify.config(projects.get("demo"))
    _registry_of(tmp_path, f"lab:\n  root: ../lab\n  aliases: [demo]\n  notify:\n{LAB}")
    lab = notify.config(projects.get("lab"))

    def old():
        flaky.up = False
        assert notify.send(demo, _msg(key="k1", body="resolved: web is down"), now=NOW + timedelta(minutes=queued)).queued

    def new():
        flaky.up = True
        msg = notify.Message("lab", "error", "web is down", host="pc", key="k1", source="alerts")
        assert notify.send(lab, msg, now=NOW + timedelta(minutes=sent)).status == "delivered"
    for step in (old, new) if queued < sent else (new, old):
        step()
    flaky.up = True
    (line,) = notify.replay(projects.load(), now=NOW + timedelta(hours=9))
    assert outbox.pending() == {} and len(flaky.posts) == (2 if leaves else 1) and ("replaced: " in line) != leaves


def test_only_a_message_that_left_replaces_the_one_of_the_old_id(tmp_path, monkeypatch, flaky):
    _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    demo = notify.config(projects.get("demo"))
    notify.send(demo, _msg(key="k1"), now=NOW)
    ((_, entry),) = outbox.pending().items()
    late = NOW + timedelta(minutes=5)
    notify.send(demo, notify.Message("lab", "error", "x", key="k1"), now=late, queue=False)   # the channel is down
    assert not notify._newer("lab", "k1", entry["payload"], late)
    flaky.up = True
    notify.send(demo, notify.Message("lab", "error", "x", key="k1"), now=late, queue=False)
    assert notify._newer("lab", "k1", entry["payload"], late)
    assert not notify._newer("lab", "k1", {"key": "k1"}, late)   # not in the outbox: its time is not known


def test_a_pointer_of_a_renamed_project_goes_with_its_new_id_and_names_none(tmp_path, monkeypatch, flaky):
    _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    notify.decision(projects.get("demo"), DIARY)
    _registry_of(tmp_path, f"lab:\n  root: ../lab\n  aliases: [demo]\n  notify:\n{LAB}")
    late = datetime.now(timezone.utc) + timedelta(hours=1)
    quiet.start(timedelta(hours=2))
    assert notify.replay(projects.load(), now=late)[0].endswith("(held)")
    assert [(r["project"], r["via"]) for r in quiet.held()] == [("", "lab")]   # its sum-up finds the project


def test_a_pointer_that_names_nobody_and_that_no_project_can_send_is_given_up(tmp_path, monkeypatch, flaky):
    _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    old = notify.Message("", "critical", notify.POINTER[1], notify.POINTER[0], "", DIARY["id"], host="")
    outbox.put("notify", "old", notify._fields(old, None), now=NOW)   # no route at critical in the whole registry
    t = NOW
    for _ in range(outbox.MAX_TRIES):
        t += timedelta(seconds=outbox.CAP_S)
        lines = notify.replay(projects.load(), now=t)
    assert lines and lines[0].startswith("outbox: gave up notify old") and outbox.pending() == {}


def test_the_command_reads_the_registry_it_was_given(tmp_path, monkeypatch, flaky):
    """The pass of a root's registry: a project it holds is not one that left, whatever the machine's own says."""
    _cfg(tmp_path, monkeypatch, ONLY_NTFY)
    notify.send(notify.config(projects.get("demo")), _msg(key="k1"), now=NOW)
    monkeypatch.delenv("BRAIN_PROJECTS")
    machine = tmp_path / "machine"   # what this machine's pointer names: a registry that holds no demo
    machine.mkdir()
    (machine / "projects.yaml").write_text("other:\n  root: ../other\n", encoding="utf-8")
    monkeypatch.setattr(paths, "pointer_root", lambda: machine)
    assert set(projects.load()) == {"other"}
    mine = projects.load(tmp_path / "brain")
    alerts.notify_pass({"projects": []}, {"other": mine["other"]}, now=NOW + timedelta(hours=1), root=tmp_path / "brain")
    assert [e["tries"] for e in outbox.pending().values()] == [0]
