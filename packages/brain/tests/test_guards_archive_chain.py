"""The archive case's chain (wi-brain-archive-auto-never-seen, brain.guards: relieved, _chain): with config.json
automation.archive_scope at chain, a coordinator archives, inside every condition of the archive case, a finished
session that a coordinator it relieved started, through any number of hand-overs; Remote Control off before it passes
in the same scope. Each link is read from the desktop app's own files. By default (children) nothing of it passes. The
rest of the file tries to get archived what must not be: another chain's session, the owner's own, a coordinator, one
that still waits or leaves something. Invented sessions, test_guards_remote_control's lab."""

import json
import shutil
import time

import pytest
from brain import automation, guards, sessions, standing
from conftest import BRAIN
from test_guards_archive import arc, asked, git, hook, work
from test_guards_archive_waits import transcript, wrap
from test_guards_remote_control import CLI, E, F, G, K, R, X, Z, call, rows
import test_guards_remote_control as rclab

lab = rclab.lab   # its fixture, the same invented sessions
H, L, M = (f"local_{c * 8}-0000-4000-8000-{c * 12}" for c in "123")
CLI.update({h: f"{h[6:14]}-cli0-4000-8000-000000000000" for h in (H, L, M)})


@pytest.fixture
def scope(tmp_path, monkeypatch):
    """scope(value, level): Ada's config.json with session-archive at ``level`` and ``automation.archive_scope`` at
    ``value`` (None: no key), read as the config.json found without BRAIN_CONFIG."""
    folder = tmp_path / "scope-brain"
    folder.mkdir()
    shutil.copy(BRAIN.parent / "rules.md", folder / "rules.md")

    def put(value, level="auto"):
        data = json.loads(BRAIN.read_text(encoding="utf-8"))
        data["automation"] = {"v": 1, "levels": {"session-archive": level},
                              **({} if value is None else {"archive_scope": value})}
        f = folder / "config.json"
        f.write_text(json.dumps(data), encoding="utf-8")
        monkeypatch.setenv("BRAIN_CONFIG", str(f))
        monkeypatch.setattr(automation, "anchor_config", lambda cfg: None)
        return f
    return put


@pytest.fixture
def chain(lab, scope):
    """E handed over to F, F to G (the caller): E and F archived, each successor detached; K and R are F's, X is
    E's. The scope is the chain's, session-archive at auto."""
    lab.put(E, name="coordinator-e", archived=True, parent=Z, detached=True)
    lab.put(F, parent=E, name="coordinator-f", archived=True, detached=True)
    lab.put(K, parent=F, name="rc-guard", detached=True)
    lab.put(X, parent=E, name="cousin", detached=True)
    work(lab, K, prs=["MERGED"])
    work(lab, X, prs=["CLOSED"])
    scope("chain")
    return lab


def raw(lab, host, **more):
    """Add keys to a session's app file (``spawn``: keys of its spawnedFrom)."""
    f = next((lab.cwd / "appdata").rglob(f"{host}.json"))
    data = json.loads(f.read_text(encoding="utf-8"))
    data.get("spawnedFrom", {}).update(more.pop("spawn", {}))
    data.update(more)
    f.write_text(json.dumps(data), encoding="utf-8")


def allowed(lab, target, caller=G, case="chain"):
    decision, reason = hook(arc(lab, target, caller=caller))
    assert decision == "allow", reason
    row = rows(lab)[-1]
    assert (row["check"], row["decision"], row["case"], row["level"]) == ("session-archive", "allowed", case, "auto")


def rc_off(lab, target, caller=G) -> tuple[str | None, str]:
    return hook(call(lab, target, False, caller=caller))


# --- what passes with the setting, and not without it ---

def test_the_predecessors_finished_session_passes_and_is_logged(chain):
    allowed(chain, K)
    assert rows(chain)[-1]["reason"] == (f"{K}, a finished session a coordinator it relieved started: no child "
                                         "blocking, its PRs merged or closed, its worktree clean or gone")


def test_the_card_says_whose_sessions_pass(chain, scope):
    chain.put(K, parent=F, name="coordinator-k", detached=True)
    assert guards.CHAIN_BOUND in asked(chain, arc(chain, K, caller=G), f"{K} is a coordinator")
    scope("children")
    reason = asked(chain, arc(chain, K, caller=G), "Without a card it passes only for")
    assert guards.ARCHIVE_BOUND in reason and guards.CHAIN_BOUND not in reason


def test_a_session_two_hand_overs_up_passes(chain):
    allowed(chain, X)


@pytest.mark.parametrize("value", [None, "children", "everything", True])
def test_by_default_and_for_any_other_value_it_is_the_card_as_before(chain, scope, value):
    scope(value)
    reason = asked(chain, arc(chain, K, caller=G), f"{K} was not started by this session, nor is it the coordinator "
                                                   "that started it")
    assert "relieved" not in reason
    decision, why = rc_off(chain, K)
    assert decision == "deny" and f"(none of the three exceptions: {K} was not started by this session)" in why, why


def test_the_level_still_says_who_confirms(chain, scope):
    scope("chain", level="ask")
    decision, reason = hook(arc(chain, K, caller=G))
    assert decision == "ask" and "its conditions hold" in reason, reason
    assert rows(chain)[-1]["case"] == "chain"
    scope("chain", level="manual")
    assert hook(arc(chain, K, caller=G))[0] == "deny"


def test_the_callers_own_sessions_and_its_predecessor_keep_their_cases(chain):
    chain.put(L, parent=G, name="lot-l")
    chain.turn(L, "idle")
    work(chain, L)
    allowed(chain, L, case="child")
    chain.put(F, parent=E, name="coordinator-f", detached=True)
    chain.turn(F, "idle")
    chain.turn(G, "running")
    chain.put(R, parent=F, name="busy", detached=True)
    work(chain, F)
    chain.note(host=F)
    allowed(chain, F, case="predecessor")


# --- a link: a coordinator by name, detached, started by one that is relieved ---

def test_a_coordinator_still_live_is_relieved_by_no_one(chain):
    """Idle is « between two turns »: F may still be at work, and a note that says otherwise is a file any session
    writes, the caller included. F is archived first, by the predecessor case; then the sessions it left."""
    chain.put(F, parent=E, name="coordinator-f", detached=True)
    chain.note(host=F)
    for kind in ("idle", "running"):
        chain.turn(F, kind)
        for target in (K, X):
            asked(chain, arc(chain, target, caller=G), f"{F} is not archived yet")
    assert rc_off(chain, K)[0] == "deny"


def test_a_second_coordinator_of_the_same_starter_makes_the_link_unsure(chain):
    """F started G to succeed it, and H for another area: no file of the app says which one relieved it."""
    chain.put(H, parent=F, name="coordinator-h", detached=True)
    chain.turn(H, "running")
    for caller in (G, H):
        asked(chain, arc(chain, K, caller=caller), f"{F} started another coordinator than {caller}")
    for name, title in (("coordinator-h", "x"), ("coordinateur-suite-b28", "x"), ("lot-h", "Coordinateur Brain — h")):
        chain.put(H, parent=F, name=name, title=title, detached=True, archived=True)
        asked(chain, arc(chain, K, caller=G), f"{F} started another coordinator than {G}")
    raw(chain, H, spawn={"userFork": True})   # the owner's copy of one: F started no other
    allowed(chain, K)


@pytest.mark.parametrize("name,title", [
    ("vcc-coordinator", "x"), ("s05-coordinator", "x"), ("vcc-k5", "VCC — coordinateur k5"),
    ("lot-h", "L'atelier de la coordinatrice"),
])
def test_a_detached_sibling_whose_words_name_a_coordinator_makes_the_link_unsure(chain, name, title):
    """Another area's coordinator, whatever the shape of its name: the sessions F left may be its own."""
    chain.put(H, parent=F, name=name, title=title, detached=True, archived=True)
    asked(chain, arc(chain, K, caller=G), f"{F} started another coordinator than {G}")
    assert rc_off(chain, K)[0] == "deny"
    chain.put(H, parent=F, name=name, title=title, archived=True)   # a child F kept: a lot about coordinators
    allowed(chain, K)


@pytest.mark.parametrize("broken,why", [
    (lambda lab: lab.put(G, parent=F, name="coordinator-g"), f"{G} is not detached"),
    (lambda lab: lab.put(G, parent=F, name="lot-coordinator", title="Coordination du Brain — coordinateur G",
                         detached=True), f"{G} is not a Brain coordinator"),
    (lambda lab: lab.put(G, parent=F, detached=True, title="coordinator-g"), f"{G} is not a Brain coordinator"),
    (lambda lab: lab.put(F, parent=E, name="lot-f", archived=True, detached=True, title="coordinator-f"),
     f"{F}, which started {G}, is not a Brain coordinator"),
    (lambda lab: lab.put(G, parent=L, name="coordinator-g", detached=True), f"{L}, which started {G}, is not"),
    (lambda lab: lab.put(G, name="coordinator-g", detached=True), f"{G} is not a Brain coordinator"),
])
def test_a_link_that_does_not_hold_breaks_the_chain(chain, broken, why):
    broken(chain)
    asked(chain, arc(chain, K, caller=G), why)
    assert rc_off(chain, K)[0] == "deny"


def test_a_middle_link_that_does_not_hold_stops_the_walk_there(chain):
    chain.put(F, parent=E, name="coordinator-f", archived=True)   # E never detached F: no hand-over
    allowed(chain, K)
    asked(chain, arc(chain, X, caller=G), f"{F} is not detached")


def test_links_that_loop_end_the_walk(chain):
    chain.put(E, name="coordinator-e", archived=True, parent=G, detached=True)
    chain.put(M, parent=Z, name="lot-m")
    chain.turn(M, "idle")
    work(chain, M)
    asked(chain, arc(chain, M, caller=G), f"{M} was not started by this session")


def test_a_chain_root_the_owner_marked_ends_the_chain(chain):
    chain.put(F, archived=True)   # the owner started F: no parent, no name
    asked(chain, arc(chain, K, caller=G), f"{F}, which started {G}, is not a Brain coordinator")
    (chain.home / "handover").mkdir(parents=True, exist_ok=True)
    (chain.home / "handover" / "roots.json").write_text(json.dumps({"roots": {F: {"at": "x"}}}), encoding="utf-8")
    allowed(chain, K)
    asked(chain, arc(chain, X, caller=G), f"{X} was not started by this session")


def test_a_parent_only_the_ledger_names_makes_no_link(chain):
    (chain.home / "ledger").mkdir(parents=True, exist_ok=True)
    chain.put(X, parent=L, name="cousin")
    work(chain, X)
    ev = {"at": "2026-12-24T10:00:00Z", "event": "session_start", "session_id": CLI[X], "host_id": X, "parent": F}
    (chain.home / "ledger" / f"events-{time.strftime('%Y-%m', time.gmtime())}.jsonl").write_text(
        json.dumps(ev) + "\n", encoding="utf-8")
    asked(chain, arc(chain, X, caller=G), f"{X} was not started by this session")


# --- what is not of the chain ---

def test_another_chains_session_asks(chain):
    chain.put(H, parent=Z, name="coordinator-h", detached=True)
    chain.put(L, parent=H, name="lot-l", detached=True)
    chain.turn(L, "idle")
    work(chain, L)
    asked(chain, arc(chain, L, caller=G), f"{L} was not started by this session")
    assert rc_off(chain, L)[0] == "deny"


def test_a_lot_of_the_chain_archives_none_of_its_siblings(chain):
    chain.put(L, parent=G, name="lot-l", detached=True)
    chain.turn(L, "running")
    asked(chain, arc(chain, K, caller=L), f"{L} is not a Brain coordinator")


@pytest.mark.parametrize("change", [
    lambda lab: lab.put(K, name="rc-guard"),                       # no parent: the owner started it
    lambda lab: raw(lab, K, spawn={"userFork": True, "btw": True}),   # the owner forked it from a session of the chain
    lambda lab: raw(lab, K, spawn={"userFork": {"at": 1}}),         # a mark, whatever its shape
    lambda lab: raw(lab, K, spawn={"userFork": {}}),
    lambda lab: raw(lab, K, autoArchiveExempt={}),
    lambda lab: raw(lab, K, autoArchiveExempt=True),               # the owner keeps it from the app's own archive
    lambda lab: raw(lab, G, spawn={"userFork": True}),             # the caller is the owner's fork, no successor
])
def test_a_session_of_the_owners_own_asks(chain, change):
    change(chain)
    work(chain, K, prs=["MERGED"])
    decision, reason = hook(arc(chain, K, caller=G))
    assert decision == "ask" and "archive_session is left to Ada's approval" in reason, reason
    assert rc_off(chain, K)[0] == "deny"


@pytest.mark.parametrize("name,title", [
    ("coordinator-k", "x"), ("coordinateur-brain-k25-b", "x"), ("lot-k", "Coordination du Brain — K"),
    ("lot-k", "Coordinateur atelier — s05"), ("lot-k", "Brain coordinator K"), ("Coordinator_k", "x"),
    ("vcc-coordinator", "x"), ("lot-k", "VCC — coordinateur k5"), ("lot-k", "Coordonnateur K"),
])
def test_a_coordinator_of_the_chain_asks_whatever_marks_it(chain, name, title):
    chain.put(K, parent=F, name=name, title=title, detached=True)
    work(chain, K)
    asked(chain, arc(chain, K, caller=G), f"{K} is a coordinator")
    assert rc_off(chain, K)[0] == "deny"


def test_a_session_that_started_a_coordinator_is_one(chain):
    chain.put(H, parent=K, name="coordinator-h", detached=True)
    asked(chain, arc(chain, K, caller=G), f"{K} is a coordinator")


# --- every other condition of the archive case ---

def _open_pr(lab):
    work(lab, K, prs=["MERGED", "OPEN"])


def _dirty(lab):
    repo = lab.cwd / "wt-k"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "a.txt").write_text("a", encoding="utf-8")
    work(lab, K, cwd=str(repo), worktreePath=str(repo))


def _child(lab):
    lab.put(L, parent=K, name="grandchild")
    lab.turn(L, "idle")


def _note_left(lab, text="## Left\n- the map's republish\n"):
    d = lab.cwd / "side-session-notes" / "local_f"
    d.mkdir(parents=True)
    (d / "lot.md").write_text(text, encoding="utf-8")
    transcript(lab, K, {"type": "assistant", "timestamp": "2026-12-08T10:30:00Z", "message": {"id": "m1", "content": [
        {"type": "tool_use", "id": "w1", "name": "Write", "input": {"file_path": str(d / "lot.md"), "content": "x"}}]}})


@pytest.mark.parametrize("change,why", [
    (_open_pr, "1 PR(s) neither merged nor closed: acme/x#11 (OPEN)"),
    (_dirty, "1 uncommitted change(s)"),
    (_child, "1 child session(s) neither archived nor detached"),
    (lambda lab: lab.turn(K, "running"), f"{K} is running, not finished"),
    (lambda lab: lab.turn(K, "asking"), f"{K} is asking, not finished"),
    (lambda lab: transcript(lab, K, wrap("Je lance la v1 ?")), "the question of its wrap-up, « Je lance la v1 ? »"),
    (_note_left, "lot.md:2 « the map's republish » (names no item"),
    (lambda lab: _note_left(lab, "x" * (2 * 1024 * 1024 + 1)), "not read"),
    (lambda lab: lab.note(host=K, age_s=48 * 3600, text=f"From {K}\n## Left\n- the map's republish\n"),
     "« the map's republish » (names no item"),   # its own hand-over note, whatever its age
])
def test_what_it_leaves_or_waits_on_asks_though_both_gates_are_off(chain, change, why):
    """The chain case holds the two gates' conditions itself: a wait and a point left never pass without the card,
    whatever config.json's guards say. Remote Control goes off only where the archive would pass."""
    change(chain)
    assert not guards.archive_waits_on() and not guards.archive_leftovers_mode()
    asked(chain, arc(chain, K, caller=G), why)
    decision, reason = rc_off(chain, K)
    assert decision == "deny" and why in reason, reason


@pytest.mark.parametrize("reader", ["waits_of", "leftovers_of"])
def test_a_wait_it_cannot_read_is_no_pass(chain, monkeypatch, reader):
    def boom(*a, **kw):
        raise OSError("the disk is gone")
    monkeypatch.setattr(guards, reader, boom)
    asked(chain, arc(chain, K, caller=G), "could not be read")
    assert rc_off(chain, K)[0] == "deny"


def test_a_transcript_a_note_list_or_a_ddr_it_cannot_read_is_no_pass(chain, monkeypatch):
    """A reader that says « none » for what it could not read would let the archive through."""
    from brain import asks, leftovers

    def locked(*a, **kw):
        raise PermissionError("in use")
    with monkeypatch.context() as m:
        m.setattr(asks, "_scan", lambda *a, **kw: (None, False))
        asked(chain, arc(chain, K, caller=G), "could not be read")
    with monkeypatch.context() as m:
        m.setattr(leftovers.mmap, "mmap", locked)
        asked(chain, arc(chain, K, caller=G), "its transcript cannot be read (PermissionError)")
    repo = chain.cwd / "records-repo"
    (repo / "records" / "ddr").mkdir(parents=True)
    (repo / "records" / "ddr" / "ddr-x.yaml").write_text(f"id: ddr-x\nasked: {{host_id: {K}\n", encoding="utf-8")
    reg = chain.cwd / "projects.yaml"
    reg.write_text(f"proj: {{root: {repo.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    asked(chain, arc(chain, K, caller=G), "could not be read")


def test_a_background_task_it_still_awaits_asks(chain, monkeypatch):
    from brain import background
    monkeypatch.setattr(background, "awaited", lambda sid, now=None, most=0: [{"task": "t1"}] if sid == CLI[K] else [])
    asked(chain, arc(chain, K, caller=G), f"{K} waits on 1 background task(s) of its own")
    allowed(chain, X)


def test_the_gate_and_the_chain_case_read_the_waits_once(chain, monkeypatch):
    seen = []
    for name in ("_waits_read", "_leftovers_read"):
        monkeypatch.setattr(guards, name, lambda *a, name=name, real=getattr(guards, name): seen.append(name) or real(*a))
    monkeypatch.setattr(guards, "archive_waits_on", lambda cfg=None: True)
    monkeypatch.setattr(guards, "archive_leftovers_mode", lambda cfg=None: "refuse")
    allowed(chain, K)
    assert seen == ["_waits_read", "_leftovers_read"]


# --- Remote Control off, the same scope ---

def test_remote_control_off_passes_in_the_same_scope(chain):
    for target in (K, X):
        decision, reason = rc_off(chain, target)
        assert decision == "allow", reason
        assert (rows(chain)[-1]["decision"], rows(chain)[-1]["case"]) == ("allowed", "archive")


def test_remote_control_on_stays_refused_in_the_chain(chain):
    decision, reason = hook(call(chain, K, True, caller=G))
    assert decision == "deny" and f"{K} was not started by this session)" in reason, reason


# --- a doubt gives the card ---

def says(origin, text, at="2026-12-08T10:30:00Z", **more):
    return {"type": "user", "turnOrigin": origin, "timestamp": at, "message": {"content": text}, **more}


def held(lab, why, target=K):
    """The card for the archive, a refusal for Remote Control off, both saying ``why``."""
    asked(lab, arc(lab, target, caller=G), why)
    decision, reason = rc_off(lab, target)
    assert decision == "deny" and why in reason, reason


def test_only_the_owners_own_message_answers_in_the_chain(chain):
    peer = says("peer", "Another Claude session sent a message: status?", isMeta=True)
    transcript(chain, K, wrap("Je lance la v1 ?"), peer, wrap())
    assert guards.waits_of(K) == []   # the gate's reading, as before
    held(chain, "« Je lance la v1 ? »")
    transcript(chain, K, wrap("Je lance la v1 ?"), says("human", "oui"), wrap())
    allowed(chain, K)


def test_a_question_above_the_archive_button_holds_in_the_chain(chain):
    ask = wrap("The deploy failed: do I roll it back, or archive?")
    ask["message"]["content"][0]["input"]["actions"] = [{"action": "archive"}]
    transcript(chain, K, ask)
    held(chain, "do I roll it back, or archive?")
    ask["message"]["content"][0]["input"]["ask"] = "Archive this session?"
    transcript(chain, K, ask)
    allowed(chain, K)


def test_the_last_paragraphs_question_holds_whatever_the_wrap_up_says(chain):
    last = {"type": "assistant", "timestamp": "2026-12-08T11:05:00Z", "message": {
        "id": "m9", "stop_reason": "end_turn",
        "content": [{"type": "text", "text": "Merged.\n\nShall I publish the v2? The tag is ready."}]}}
    transcript(chain, K, wrap(), last)
    f = chain.cwd / "claude-config" / "projects" / "E--lab" / f"{CLI[K]}.jsonl"
    f.write_text("".join(f.read_text(encoding="utf-8").splitlines(keepends=True)[:-1]), encoding="utf-8")
    held(chain, "a question in what it wrote, « Shall I publish the v2? »")


@pytest.mark.parametrize("age_s,holds", [(60, True), (3540, True), (3660, False), (-600, True), (None, True)])
def test_the_owners_last_message_under_an_hour_old_holds(chain, age_s, holds):
    """They may be reading the answer, or about to write again."""
    at = "" if age_s is None else time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - age_s))
    transcript(chain, K, says("human", "one more thing", at=at))
    if holds:
        held(chain, "wrote to it less than 1 h ago")
    else:
        allowed(chain, K)
        assert rc_off(chain, K)[0] == "allow"


def test_a_message_the_owner_queued_counts_and_another_sessions_does_not(chain):
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 60))
    transcript(chain, K, says("peer", "Another Claude session sent a message: done?", at=at, isMeta=True))
    allowed(chain, K)
    transcript(chain, K, {"type": "attachment", "timestamp": at, "attachment": {
        "type": "queued_command", "prompt": "go on", "origin": {"kind": "human"}}})
    held(chain, "wrote to it less than 1 h ago")


def tool(name, text, tid="p1", age_s=60.0, res=None, **inp):
    """A tool's call ``age_s`` ago, and its result."""
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - age_s))
    return ({"type": "assistant", "timestamp": at, "message": {"id": "m5", "content": [
                {"type": "tool_use", "id": tid, "name": name, "input": inp}]}},
            {"type": "user", "timestamp": at, "toolUseResult": res, "message": {"content": [
                {"type": "tool_result", "tool_use_id": tid, "content": text}]}})


@pytest.mark.parametrize("recs,why", [
    (tool("mcp__ccd_session__start_session", 'Proposed "The next lot" (task_id: task_1a2b).',
          initiation="own_initiative", title="The next lot"), "the proposal card « The next lot » (task_1a2b)"),
    (tool("ScheduleWakeup", "Next wakeup scheduled", delaySeconds=1200, prompt="go on"), "a wakeup it set for"),
    (tool("CronCreate", "Scheduled recurring job e93e4f9a (Every day at 10:41 AM).", cron="41 10 * * *"),
     "its cron e93e4f9a"),
])
def test_what_it_still_has_standing_holds(chain, recs, why):
    transcript(chain, K, *recs)
    held(chain, why)


def test_what_stands_and_cannot_be_read_holds(chain, monkeypatch):
    def locked(*a, **kw):
        raise PermissionError("in use")
    monkeypatch.setattr(standing, "of", locked)
    asked(chain, arc(chain, K, caller=G), "could not be read")
    assert rc_off(chain, K)[0] == "deny"


@pytest.mark.parametrize("text", [
    "{", "[]", "{}", json.dumps({"sessionId": ""}), json.dumps({"cliSessionId": "x"}),
    json.dumps({"sessionId": "local_44444444-0000-4000-8000-444444444444"}),   # another's, under this one's name
])
def test_an_app_file_that_cannot_be_read_holds_the_chain_alone(chain, text):
    """It may be the coordinator, or the child, that the walk does not see."""
    bad = next((chain.cwd / "appdata").rglob(f"{K}.json")).with_name(f"{M}.json")
    bad.write_text(text, encoding="utf-8")
    held(chain, f"{M}.json cannot be read")
    chain.put(L, parent=G, name="lot-l")
    chain.turn(L, "idle")
    work(chain, L)
    allowed(chain, L, case="child")
    index = sessions.app_index(cached=False)
    assert M not in index and K in index


def _grow(lab, host):
    f = lab.cwd / "claude-config" / "projects" / "E--lab" / f"{CLI[host]}.jsonl"
    with f.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(wrap("Et la v2 ?")) + "\n")


@pytest.mark.parametrize("when", ["_archive_left", "waits_of", "leftovers_of"])
def test_a_transcript_written_while_it_is_judged_holds(chain, monkeypatch, when):
    """Each condition is read once: what the session wrote since the first look would not be seen."""
    real = getattr(guards, when)

    def late(*a, **kw):
        got = real(*a, **kw)
        _grow(chain, K)
        return got
    monkeypatch.setattr(guards, when, late)
    why = "was written to while it was judged" if when == "leftovers_of" else "Et la v2 ?"   # read at once, before
    transcript(chain, K, wrap())
    asked(chain, arc(chain, K, caller=G), why)
    transcript(chain, K, wrap())
    decision, reason = rc_off(chain, K)
    assert decision == "deny" and why in reason, reason


def test_a_transcript_written_since_the_gates_reading_holds(chain, monkeypatch):
    """The gate's answer serves the chain case: the first look is the gate's."""
    transcript(chain, K, wrap())
    monkeypatch.setattr(guards, "archive_waits_on", lambda cfg=None: True)
    real = guards._leftovers_gate

    def between(*a, **kw):
        f = chain.cwd / "claude-config" / "projects" / "E--lab" / f"{CLI[K]}.jsonl"
        with f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "system", "subtype": "notice"}) + "\n")
        return real(*a, **kw)
    monkeypatch.setattr(guards, "_leftovers_gate", between)
    asked(chain, arc(chain, K, caller=G), "was written to while it was judged")


def test_an_old_hand_over_note_holds_with_the_leftovers_gate_on(chain, monkeypatch):
    """The gate reads a note 6 h old at most and lets the call go on: the chain case reads it whatever its age."""
    monkeypatch.setattr(guards, "archive_leftovers_mode", lambda cfg=None: "refuse")
    chain.note(host=K, age_s=48 * 3600, text=f"From {K}\n## Left\n- the map's republish\n")
    asked(chain, arc(chain, K, caller=G), "« the map's republish » (names no item")
    chain.note(host=K, age_s=48 * 3600, text=f"From {K}\n## Left\nnone\n")
    allowed(chain, K)


def test_a_session_placed_under_another_chains_coordinator_holds(chain):
    """The app's window nests a session under another one: its file says so apart from who started it."""
    chain.put(H, parent=Z, name="coordinator-h", detached=True)
    chain.turn(H, "running")
    raw(chain, K, displayParentSessionId=H)
    held(chain, f"{K} was placed under {H}, which is not of this chain")
    for own in (F, E, G):   # its starter, one further up, the caller
        raw(chain, K, displayParentSessionId=own)
        allowed(chain, K)


def test_a_session_that_ran_on_another_machine_holds(chain):
    """Its folder is there: here it would read as gone. Only that the key is there is read, never what it holds."""
    raw(chain, K, sshConfig={"host": "far"}, worktreePath="/srv/far/wt")
    held(chain, f"{K} ran on another machine")
    assert sessions.app_meta(K)["remote"] is True and "far" not in json.dumps(sessions.app_meta(K))


def test_a_session_two_account_folders_hold_holds_the_chain(chain):
    """One of the two copies may hide who started it: the index keeps one."""
    f = next((chain.cwd / "appdata").rglob(f"{X}.json"))
    other = chain.cwd / "appdata" / "Claude-Data" / "claude_z" / "claude-code-sessions" / "a" / "o"
    other.mkdir(parents=True)
    shutil.copy(f, other / f.name)
    held(chain, f"{X}.json cannot be read")


def test_a_register_of_worktrees_it_cannot_read_holds(chain):
    f = chain.cwd / "appdata" / "Claude-Data" / "claude_t" / "git-worktrees.json"
    for text in ("{", json.dumps({"worktrees": {"w": {"path": "C:/x"}}})):
        f.write_text(text, encoding="utf-8")
        held(chain, "the app's register of worktrees cannot be read")
    f.write_text(json.dumps({"worktrees": {}}), encoding="utf-8")
    allowed(chain, K)


def test_the_tasks_it_awaits_are_read_in_the_whole_transcript(chain, monkeypatch):
    from brain import background
    seen = []
    monkeypatch.setattr(background, "awaited", lambda sid, now=None, most=0: seen.append(most) or [])
    allowed(chain, K)
    assert seen == [guards.CHAIN_READ]
    monkeypatch.setattr(guards, "CHAIN_READ", 10)
    held(chain, "the tasks it awaits cannot be read")


@pytest.mark.parametrize("text,why", [
    ("## Not done\n```bash\nbrain migrate --apply\n```\n", "« Not done » says something in no point"),
    ("## Follow-up: republish the map by hand\n", "says something in no point"),
    ("## Left\nnone\n## Not done\n### The map to republish\n", "« Not done » says something in no point"),
])
def test_a_left_section_that_says_something_in_no_point_holds(chain, text, why):
    _note_left(chain, text)
    held(chain, why)


@pytest.mark.parametrize("text", ["## Left\n", "## Left: none\n", "## Left\nnone\n", "## Left\n```\n```\n",
                                  "## Left\n- [x] now: done\n```bash\nbrain migrate\n```\n"])
def test_a_left_section_that_says_nothing_more_does_not_hold(chain, text):
    _note_left(chain, text)
    allowed(chain, K)
