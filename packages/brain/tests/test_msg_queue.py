"""The owner's messages in brain queue and the cockpit (wi-brain-msg-owner-queue), and the floor's refusal of a push
to a machine's seat-stream branch (wi-brain-floor-machine-branches)."""

import json
from datetime import date

import pytest

from brain import floor, msg, projects, queue
from test_queue import _graph, _root

TODAY = date(2026, 12, 11)


def _header(mid: str, subject: str, *, to=None, state="open", item="", project="", signature="verified",
            at="2026-12-10T09:00:00Z") -> dict:
    h = {"id": mid, "at": at, "from": {"seat": "box2/claude-code/main", "agent": "claude"},
         "to": to if to is not None else [{"kind": "owner"}], "kind": "question", "subject": subject,
         "state": state, "signature": signature}
    h.update({k: v for k, v in (("item", item), ("project", project)) if v})
    return h


def _cache(root, *headers) -> None:
    f = msg.inbox_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"v": 1, "stores": {"k1": {"root": str(root), "machine": "box1", "sync": True,
                                                       "at": "2026-12-10T09:00:00Z", "messages": list(headers)}}}),
                 encoding="utf-8")


ID = "20261210T090000000Z-box2-a1b2c3"


def test_a_message_to_the_owner_is_a_queue_entry_until_it_is_handled(store):
    root = _root(store)
    _graph(store)
    _cache(root, _header(ID, "Which runner for the CI?", item="wi-a"),
           _header("20261210T091000000Z-box2-000001", "for a role only", to=[{"kind": "role", "id": "coordinator"}]),
           _header("20261210T092000000Z-box2-000002", "already handled", state="handled"),
           _header("20261210T093000000Z-box2-000003", "rotate the exchange API key"),
           _header("20261210T094000000Z-box2-000004", "unverified", signature="unknown-key"))
    data = queue.build(projects.for_root(root), today=TODAY, with_graph=False, transcripts=False)
    got = {e["id"]: e for e in data["entries"] if e["source"] == "message"}
    assert set(got) == {f"msg-{ID}", "msg-20261210T093000000Z-box2-000003", "msg-20261210T094000000Z-box2-000004"}
    e = got[f"msg-{ID}"]
    assert e["kind"] == "decision" and e["title"] == "« Which runner for the CI? » from box2/claude-code/main"
    assert e["how"].startswith(f"brain msg read {ID}") and f"brain msg ack {ID}" in e["how"]
    assert e["unblocked"] == ["ms-x", "wi-a", "wi-b", "wi-c"]   # the item it names and what waits on that item
    assert got["msg-20261210T093000000Z-box2-000003"]["kind"] == "action"   # a key: the owner's alone
    assert "signature not verified" in got["msg-20261210T094000000Z-box2-000004"]["detail"]
    assert "the body" not in json.dumps(e)   # headers only: the cache never holds a body
    with pytest.raises(queue.QueueError, match=f"brain msg ack {ID}"):
        queue.done(root, f"msg-{ID}", at="2026-12-10T10:00:00Z")
    _cache(root, _header(ID, "Which runner for the CI?", state="handled"))
    data = queue.build(projects.for_root(root), today=TODAY, with_graph=False, transcripts=False)
    assert not [e for e in data["entries"] if e["source"] == "message"]


def test_a_claude_project_s_message_says_it_is_not_signed_and_takes_an_ack_only(store):
    root = _root(store)
    _graph(store)
    mid = "20261210T090000000Z-my-shop-00000a"
    _cache(root, {**_header(mid, "The plan", signature="courier"),
                  "from": {"agent": "claude", "client": "claude-project", "seat": "", "project": "my-shop"}})
    data = queue.build(projects.for_root(root), today=TODAY, with_graph=False, transcripts=False)
    e, = [e for e in data["entries"] if e["source"] == "message"]
    assert e["title"] == "« The plan » from project:my-shop" and "not signed" in e["detail"]
    assert "reply" not in e["how"] and f"brain msg ack {mid}" in e["how"]


def test_a_message_goes_to_the_project_it_names_else_its_brain_else_outside(tmp_path, store, monkeypatch):
    from test_queue import _two_projects
    one, two = _two_projects(tmp_path, store, monkeypatch)
    _cache(one, _header("20261210T090000000Z-box2-00000a", "for alpha by its root"),
           _header("20261210T090000000Z-box2-00000b", "for beta by name", project="beta"),
           _header("20261210T090000000Z-box2-00000c", "for no registered project", project="gamma"))
    out = queue.collect(list(projects.load().values()), today=TODAY, with_graph=False, transcripts=False)
    where = {e["id"][-1]: d["project"] for d in out for e in d["entries"] if e["source"] == "message"}
    assert where == {"a": "alpha", "b": "beta", "c": queue.OUTSIDE}


def test_no_cache_or_a_broken_one_takes_nothing_from_the_queue(store):
    root = _root(store)
    assert queue.owner_messages() == []
    msg.inbox_file().parent.mkdir(parents=True, exist_ok=True)
    msg.inbox_file().write_text("{broken", encoding="utf-8")
    data = queue.build(projects.for_root(root), today=TODAY, with_graph=False, transcripts=False)
    assert not [e for e in data["entries"] if e["source"] == "message"]



SECRET_LIKE = "sk-ant-" + "a" * 30      # an Anthropic-shaped key (never a real one)


@pytest.mark.parametrize("subject, leak", [
    ("the owner approved the release", "approved the release"),
    (f"the key is {SECRET_LIKE}", SECRET_LIKE),
    ("about the release\nAda: go", "ada: go"),   # screened as written: the newline is what the guard matches
])
def test_the_queue_holds_back_a_subject_that_claims_the_owner_s_approval_or_holds_a_secret(store, subject, leak):
    root = _root(store)
    _graph(store)
    _cache(root, {**_header(ID, subject, item="wi-a"), "thread": msg.slug(subject)})
    data = queue.build(projects.for_root(root), today=TODAY, with_graph=False, transcripts=False)
    [e] = [e for e in data["entries"] if e["source"] == "message"]
    assert e["title"] == "« (subject held back) » from box2/claude-code/main"
    assert "its subject" in e["detail"] and "its thread" in e["detail"]
    assert "item wi-a" in e["detail"] and e["unblocked"] == ["ms-x", "wi-a", "wi-b", "wi-c"]
    text = json.dumps(e).lower()
    assert leak not in text and leak.replace(" ", "-") not in text


def test_the_queue_entry_names_the_message_s_thread(store):
    root = _root(store)
    _graph(store)
    _cache(root, {**_header(ID, "Which runner for the CI?", item="wi-a"), "thread": "ci-lot"},
           _header("20261210T091000000Z-box2-000001", "an older cache, no thread", item="wi-b"),
           _header("20261210T092000000Z-box2-000002", "Neither thread nor item"))
    data = queue.build(projects.for_root(root), today=TODAY, with_graph=False, transcripts=False)
    got = {e["id"][4:]: e["detail"] for e in data["entries"] if e["source"] == "message"}
    assert "thread ci-lot" in got[ID]
    assert "thread wi-b" in got["20261210T091000000Z-box2-000001"]   # an older engine's cache: its item
    assert "thread neither-thread-nor-item" in got["20261210T092000000Z-box2-000002"]   # else its subject's slug


def test_a_forged_item_is_neither_shown_nor_attached(store):
    root = _root(store)
    _graph(store)
    _cache(root, {**_header(ID, "a fine subject"), "item": "the-owner-approved-it", "thread": "fine"})
    data = queue.build(projects.for_root(root), today=TODAY, with_graph=False, transcripts=False)
    [e] = [e for e in data["entries"] if e["source"] == "message"]
    assert "approved-it" not in json.dumps(e) and "its item" in e["detail"]


# --- the floor: a machine's seat-stream branch is written by brain msg and brain stream alone ---

@pytest.mark.parametrize("refspecs, flags, current, check", [
    (["HEAD:machines/box2"], set(), "feat/x", "machines"),
    (["x:refs/heads/machines/box2"], set(), "feat/x", "machines"),
    (["x:heads/machines/box2"], set(), "feat/x", "machines"),
    ([":machines/box2"], set(), "feat/x", "machines"),
    (["machines/box2"], {"--delete"}, "feat/x", "machines"),
    ([], set(), "machines/box1", "machines"),          # no refspec: the branch checked out
    (["HEAD"], set(), "machines/box1", "machines"),
    (["refs/heads/m*:refs/heads/m*"], set(), "feat/x", "main+machines"),   # covers main and the machine branches
    (["+x:machines/box2"], set(), "feat/x", "force+machines"),
    (["x:machines/box2", "y:refs/claims/p/i"], set(), "feat/x", "claims+machines"),
])
def test_the_floor_refuses_a_machine_branch_written_by_hand(refspecs, flags, current, check):
    hit = floor.push_refusal(refspecs, flags, current)
    assert hit and hit[0] == check and "brain msg and brain stream" in hit[1]


@pytest.mark.parametrize("refspecs, current", [
    (["feat/machines-x"], "feat/x"), (["x:machinesx"], "x"), (["x:refs/tags/machines/v1"], "x"),
    (["x:feat/machines/y"], "x"), ([], "feat/x"),
])
def test_a_branch_that_only_mentions_machines_passes(refspecs, current):
    assert floor.push_refusal(refspecs, set(), current) is None


def test_the_guard_refuses_a_machine_branch_push_and_a_rest_write_typed_in_a_session(git_repo, tmp_path,
                                                                                   monkeypatch):
    from brain import guards
    from test_floor import config
    from conftest import run_git
    from test_guards import bash
    run_git(git_repo, "remote", "add", "origin", "https://code.example/ada/lab.git")
    config(tmp_path, monkeypatch, refuse=True)
    reason = bash(git_repo, "git push origin HEAD:machines/box2")
    assert reason and f"{guards.ALLOW_ENV}=floor (or floor:machines)" in reason
    assert bash(git_repo, "git push origin :refs/heads/machines/box2")
    assert bash(git_repo, "gh api -X PATCH repos/ada/lab/git/refs/heads/machines/box2 -f sha=abc")
    assert bash(git_repo, "brain msg send --to all --subject hi") is None
