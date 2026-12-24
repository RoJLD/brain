"""The archive gate (wi-brain-archive-gate, brain.guards: archive_waits): with config.json guards.archive_waits on, an
archive_session call is refused while its target waits on the owner (a question at the end of its transcript with no
answer from them since, a PR neither merged nor closed, a DDR it asked still pending), whoever calls and whatever the
archive case; the refusal says what waits and how to go on, and BRAIN_GUARD_ALLOW=owner:archive-waits lifts it. Off by
default: the archive case alone decides, as before. Invented sessions, test_guards_remote_control's lab."""

import json
import shutil

import pytest
from brain import guards
from conftest import BRAIN
from test_guards_archive import arc, hook, passed, work
from test_guards_remote_control import CLI, K, R, X, rows
import test_guards_remote_control as rclab

lab = rclab.lab   # its fixture, the same invented sessions
WRAP = "mcp__ccd_turn__wrap_up"


@pytest.fixture
def gate(tmp_path, monkeypatch):
    """Ada's brain with config.json guards.archive_waits true."""
    folder = tmp_path / "gate-brain"
    folder.mkdir()
    shutil.copy(BRAIN.parent / "rules.md", folder / "rules.md")
    data = json.loads(BRAIN.read_text(encoding="utf-8"))
    data.setdefault("guards", {})[guards.WAITS_KEY] = True
    cfg = folder / "config.json"
    cfg.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    return cfg


def transcript(lab, host, *recs):
    """``host``'s transcript: the owner's prompt, then ``recs``, then a final message (the session idle)."""
    first = {"type": "user", "turnOrigin": "human", "timestamp": "2026-12-08T10:00:00Z",
             "message": {"content": "build it"}}
    last = {"type": "assistant", "timestamp": "2026-12-08T11:05:00Z",
            "message": {"id": "m9", "stop_reason": "end_turn", "content": [{"type": "text", "text": "Done."}]}}
    f = lab.cwd / "claude-config" / "projects" / "E--lab" / f"{CLI[host]}.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in (first, *recs, last)), encoding="utf-8")


def wrap(ask=""):
    return {"type": "assistant", "timestamp": "2026-12-08T11:04:00Z", "message": {"id": "m2", "content": [
        {"type": "tool_use", "id": "w1", "name": WRAP, "input": {"recap": "Merged.", **({"ask": ask} if ask else {})}}]}}


def refused(p, *why):
    decision, reason = hook(p)
    assert decision == "deny", reason
    assert "archive_session refused" in reason and "waits on Ada" in reason, reason
    assert "BRAIN_GUARD_ALLOW=owner:archive-waits" in reason and "Ada archives it in the app" in reason, reason
    for w in why:
        assert w in reason, reason
    return reason


def test_off_by_default_a_finished_child_with_a_question_still_passes(lab):
    work(lab, K, prs=["MERGED"])
    transcript(lab, K, wrap("Je lance la v1 ?"))
    assert not guards.archive_waits_on()
    assert passed(arc(lab, K))


def test_on_a_child_whose_question_is_unanswered_is_refused_and_logged(lab, gate):
    work(lab, K, prs=["MERGED"])
    transcript(lab, K, wrap("Je lance la v1 ?"))
    refused(arc(lab, K), "the question of its wrap-up, « Je lance la v1 ? » (2026-12-08 11:04 UTC), has no answer "
                         "from Ada since")
    [row] = rows(lab)
    assert (row["guard"], row["check"], row["decision"], row["case"]) == ("owner", "archive-waits", "denied", "waits")


def test_on_a_child_with_nothing_waiting_passes_as_before(lab, gate):
    work(lab, K, prs=["MERGED"])
    transcript(lab, K, wrap())
    assert passed(arc(lab, K))


def test_on_an_answer_relayed_by_message_clears_it_at_the_next_wrap_up(lab, gate):
    work(lab, K, prs=["MERGED"])
    relay = {"type": "user", "turnOrigin": "peer", "isMeta": True, "timestamp": "2026-12-08T11:10:00Z",
             "message": {"content": "Another Claude session sent a message: Ada says go"}}
    transcript(lab, K, wrap("Go?"), relay, wrap())
    assert passed(arc(lab, K))


def test_on_an_open_pr_and_a_pending_ddr_are_named(lab, gate, monkeypatch):
    """The DDRs are the registered projects' records (what brain queue lists), never the capture's ledger, whose
    pending rows nothing settles."""
    work(lab, K, prs=["MERGED", "OPEN"])
    transcript(lab, K, wrap())
    root = lab.cwd / "proj"
    ddrs = root / "records" / "ddr"
    ddrs.mkdir(parents=True)
    reg = lab.cwd / "projects.yaml"
    reg.write_text(f"proj: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    for name, status, by in (("x", "pending", {"by": CLI[K]}), ("y", "answered", {"by": CLI[K]}),
                             ("z", "pending", {"by": "someone-else", "host_id": K}), ("w", "pending", {"by": "other"})):
        (ddrs / f"ddr-2026-12-08-{name}.yaml").write_text(json.dumps(
            {"id": f"ddr-2026-12-08-{name}", "status": status, "asked": by}), encoding="utf-8")
    (ddrs / "broken.yaml").write_text(f"{CLI[K]}: [unclosed", encoding="utf-8")
    ledger = lab.home / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "ddr-2026-12.jsonl").write_text(json.dumps(
        {"id": "ddr-2026-12-08-y", "status": "pending", "asked": {"by": CLI[K]}}) + "\n", encoding="utf-8")
    reason = refused(arc(lab, K), "its PR(s) acme/x#11 neither merged nor closed",
                     "the DDR(s) it asked ddr-2026-12-08-x, ddr-2026-12-08-z still pending")
    assert "ddr-2026-12-08-y" not in reason and "ddr-2026-12-08-w" not in reason


def test_on_any_caller_and_any_case_is_refused(lab, gate):
    """X is not F's: outside the archive's cases (the owner's card) when nothing waits, refused when something does."""
    work(lab, X)
    transcript(lab, X, wrap("Ready?"))
    refused(arc(lab, X), "« Ready? »")


def test_the_owners_override_lifts_it_and_is_logged(lab, gate, monkeypatch):
    work(lab, K, prs=["MERGED"])
    transcript(lab, K, wrap("Je lance la v1 ?"))
    monkeypatch.setenv(guards.ALLOW_ENV, "owner:archive-waits")
    assert passed(arc(lab, K))
    assert ("overridden", "archive-waits") in {(r["decision"], r["check"]) for r in rows(lab)}


def test_a_target_that_is_no_app_id_is_left_to_the_archive_case(lab, gate):
    assert guards.archive_waits(arc(lab, "f1-tree")) == ""
    assert guards.archive_waits(arc(lab, R)) == ""   # running, no question: the archive case says why it asks


def test_off_the_archive_case_reads_no_transcript(lab, monkeypatch):
    """The archive case reads the children's verdicts alone: their questions only with the key on, or for brain
    handover check."""
    from brain import asks
    monkeypatch.setattr(asks, "of_session", lambda h: pytest.fail(f"read {h}'s transcript"))
    work(lab, K, prs=["MERGED"])
    assert passed(arc(lab, K))


# --- an archive button under a real question: it passes the gate, never without a trace ---

def offered(ask):
    rec = wrap(ask)
    rec["message"]["content"][0]["input"]["actions"] = [{"action": "archive"}]
    return rec


def test_a_real_question_above_the_archive_button_is_named_in_the_ledgers_row(lab, gate):
    work(lab, K, prs=["MERGED"])
    ask = "The deploy failed: do I roll it back, or archive?"
    transcript(lab, K, offered(ask))
    assert passed(arc(lab, K))
    [row] = rows(lab)
    assert (row["check"], row["case"]) == ("session-archive", "child")
    assert f"its wrap-up asked « {ask} » above its archive button, unanswered" in row["reason"], row


def test_the_plain_offer_of_the_archive_and_no_offer_leave_the_row_as_it_was(lab, gate):
    work(lab, K, prs=["MERGED"])
    for rec in (offered("Archive this session?"), wrap()):
        transcript(lab, K, rec)
        assert passed(arc(lab, K))
        assert "asked" not in rows(lab)[-1]["reason"]


def test_an_answer_relayed_by_message_clears_the_question_under_an_archive_button(lab, gate):
    """What the refusal advises: relay the answer, and the question clears at the next wrap-up."""
    work(lab, K, prs=["MERGED"])
    relayed = {"type": "user", "turnOrigin": "peer", "isMeta": True, "timestamp": "2026-12-08T11:10:00Z",
               "message": {"content": "Another Claude session sent a message: Ada says go"}}
    transcript(lab, K, wrap("Je lance la v1 ?"), relayed, offered("Archive this session?"))
    assert passed(arc(lab, K))
