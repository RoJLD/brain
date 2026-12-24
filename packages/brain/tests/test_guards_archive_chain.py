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
from brain import automation, guards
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
        m.setattr(asks, "_scan", lambda path, limit: (None, False))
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
    monkeypatch.setattr(background, "awaited", lambda sid, now=None: [{"task": "t1"}] if sid == CLI[K] else [])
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
