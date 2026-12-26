"""wi-brain-claims (spec-brain-multi-seat § 3.2, MS-3, OW-1, OW-3, OW-4): a claim per item as a create-only ref
refs/claims/<project>/<item> on the planning repo's remote, its commit holding claim/v1; every operation a
compare-and-swap; a 6 h lease the Stop hook renews; coordination.claims off at one seat, on from two, failing closed;
the floor refuses a claim ref written by hand. Real git, a bare repository as the remote; invented seats."""

import json
import shutil
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from brain import capture, claims, cli
from conftest import git_init, run_git

FIXTURE = Path(__file__).parent / "fixtures" / "claims" / "claim-v1.json"
T0 = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
A, B = "box1/claude-code/main", "box2/claude-code/second"
SID_A, SID_B = "0f1e2d3c-4b5a-6978-8a9b-0c1d2e3f4a5b", "1a2b3c4d-5e6f-4a1b-8c2d-3e4f5a6b7c8d"


@pytest.fixture
def remote(tmp_path, git_repo):
    """A bare remote and two clones of the planning repo (git_repo: items wi-a and wi-b), as two machines."""
    bare = git_init(tmp_path / "remote.git", bare=True)
    run_git(git_repo, "remote", "add", "origin", str(bare))
    run_git(git_repo, "push", "-q", "origin", "main")
    other = tmp_path / "clone-b"
    run_git(tmp_path, "clone", "-q", str(bare), str(other))
    return claims.Store(git_repo), claims.Store(other), bare


def _remote_refs(bare) -> dict:
    out = run_git(bare, "for-each-ref", "--format=%(objectname) %(refname)", "refs/claims/")
    return {ref: sha for sha, ref in (ln.split(" ", 1) for ln in out.splitlines())}


# --- the format ---

def test_the_claim_v1_fixture_is_read_and_its_unknown_field_kept():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    c = claims.Claim.from_payload(data, "abc")
    assert (c.project, c.item, c.seat, c.lot, c.session, c.branch) == ("lab", "wi-a", A, "lot-a", SID_A,
                                                                        "claude/lot-a")
    assert c.unknown == ["reviewer"] and c.payload()["reviewer"] == data["reviewer"]   # kept on a renew
    assert set(claims.FIELDS) <= set(c.payload()) and c.ref == "refs/claims/lab/wi-a"
    assert c.stale(T0 + timedelta(hours=7)) and not c.stale(T0 + timedelta(hours=5))
    newer = claims.Claim.from_payload({**data, "v": 2})
    assert newer.v == 2 and newer.payload()["v"] == 2   # a newer v read as it is
    assert claims.Claim(project="p", item="i", seat="s", lease_until="junk").stale()   # unreadable: breakable
    for bad in (None, [], {"project": "lab"}, {"item": "wi-a"}):
        with pytest.raises(claims.ClaimError):
            claims.Claim.from_payload(bad)


@pytest.mark.parametrize("name", ["", "a/b", "..x", "x..y", "x.lock", "-x", "x y", "x:y", "x~1", "é"])
def test_a_name_that_cannot_make_a_ref_is_refused(name):
    with pytest.raises(claims.ClaimError):
        claims.ref_of("lab", name)
    with pytest.raises(claims.ClaimError):
        claims.ref_of(name, "wi-a")


# --- on or off ---

def test_claims_are_off_at_one_seat_and_on_from_two_unless_config_says():
    assert claims.mode({}, seats=[])[0] == "off" and claims.mode({}, seats=["s"])[0] == "off"
    assert claims.mode({}, seats=["s", "t"])[0] == "on"
    assert claims.mode({"coordination": {"claims": "on"}}, seats=[]) == ("on", "config.json coordination.claims is on")
    assert claims.mode({"coordination": {"claims": "off"}}, seats=["s", "t"])[0] == "off"
    assert claims.mode({"coordination": {"claims": "maybe"}}, seats=[])[0] == "off"   # not a mode: unset
    assert claims.mode({"coordination": "junk"}, seats=["s", "t"])[0] == "on"


def test_the_key_is_owner_only():
    from brain import configset
    assert configset.owner_only("coordination.claims")


# --- the compare-and-swap, on a real remote ---

def test_one_seat_claims_and_the_other_is_refused_with_the_holder_named(remote):
    a, b, bare = remote
    got = claims.take(a, "lab", ["wi-a"], seat=A, lot="lot-a", session=SID_A, branch="claude/x", now=T0)
    assert [c.item for c in got] == ["wi-a"] and _remote_refs(bare) == {"refs/claims/lab/wi-a": got[0].sha}
    with pytest.raises(claims.ClaimError) as exc:
        claims.take(b, "lab", ["wi-a"], seat=B, session=SID_B, now=T0)
    assert exc.value.code == 1 and A in str(exc.value) and "lot lot-a" in str(exc.value)
    seen = claims.read(b)
    assert [(c.item, c.seat, c.lot, c.branch, c.lease_until) for c in seen] == [
        ("wi-a", A, "lot-a", "claude/x", "2026-12-07T16:00:00Z")]
    commit = run_git(bare, "cat-file", "-p", got[0].sha)
    assert "parent" not in commit and "brain claim <claims@brain.invalid>" in commit   # a root commit, never the user
    assert run_git(bare, "ls-tree", "--name-only", got[0].sha).split() == ["claim.json"]


def test_another_session_of_the_same_seat_is_another_worker(remote):
    a, b, _ = remote
    claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)
    with pytest.raises(claims.ClaimError):
        claims.take(b, "lab", ["wi-a"], seat=A, session=SID_B, now=T0)
    again = claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0 + timedelta(hours=1))
    assert again[0].lease_until == "2026-12-07T17:00:00Z"   # its own claim again: renewed


def test_a_lot_holds_all_its_items_or_none(remote):
    a, b, bare = remote
    claims.take(b, "lab", ["wi-b"], seat=B, session=SID_B, now=T0)
    with pytest.raises(claims.ClaimError) as exc:
        claims.take(a, "lab", ["wi-a", "wi-b"], seat=A, session=SID_A, now=T0)
    assert "released: wi-a" in str(exc.value)
    assert set(_remote_refs(bare)) == {"refs/claims/lab/wi-b"}   # what the call took, released


def test_two_seats_racing_for_one_item_leave_one_winner(remote):
    a, b, bare = remote
    results = {}

    def go(name, st, seat):
        try:
            results[name] = claims.take(st, "lab", ["wi-a"], seat=seat, session=name, now=T0)[0].sha
        except claims.ClaimError as exc:
            results[name] = (exc.code, str(exc))

    threads = [threading.Thread(target=go, args=args) for args in (("a", a, A), ("b", b, B))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    winners = [v for v in results.values() if isinstance(v, str)]
    losers = [v for v in results.values() if not isinstance(v, str)]
    assert len(winners) == 1 and [code for code, _ in losers] == [1], losers
    assert _remote_refs(bare) == {"refs/claims/lab/wi-a": winners[0]}


def test_renew_release_and_break_move_the_ref_from_the_sha_it_holds(remote):
    a, b, bare = remote
    first = claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, note="x " * 300, now=T0)[0]
    assert len(first.note) <= claims.NOTE_MAX
    with pytest.raises(claims.ClaimError) as exc:
        claims.release(b, "lab", ["wi-a"], seat=B)   # not B's
    assert exc.value.code == 1
    with pytest.raises(claims.ClaimError) as exc:
        claims.break_(b, "lab", ["wi-a"], now=T0 + timedelta(hours=5))   # still live
    assert "has not run out" in str(exc.value)
    renewed = claims.renew(a, "lab", None, seat=A, session=SID_A, now=T0 + timedelta(hours=5))[0]
    assert renewed.sha != first.sha and renewed.at == first.at and renewed.lease_until == "2026-12-07T21:00:00Z"
    assert _remote_refs(bare) == {"refs/claims/lab/wi-a": renewed.sha}
    with pytest.raises(claims.ClaimError):
        claims.break_(b, "lab", ["wi-a"], now=T0 + timedelta(hours=7))   # renewed: live again
    broken = claims.break_(b, "lab", ["wi-a"], now=T0 + timedelta(hours=12))
    assert broken[0].sha == renewed.sha and _remote_refs(bare) == {}
    assert claims.take(b, "lab", ["wi-a"], seat=B, session=SID_B, now=T0 + timedelta(hours=12))
    assert [c.item for c in claims.release(b, "lab", None, seat=B, session=SID_B)] == ["wi-a"] and _remote_refs(bare) == {}
    with pytest.raises(claims.ClaimError) as exc:
        claims.release(b, "lab", ["wi-a"], seat=B)
    assert "is not claimed" in str(exc.value)


def test_the_brain_pre_push_hook_lets_every_claim_operation_through(remote):
    from brain import prepush
    a, b, bare = remote
    prepush.apply(prepush.plan(a.repo))   # OW-6's hook, as brain prepush install --apply writes it
    assert (a.repo / ".git" / "hooks" / "pre-push").is_file()
    c = claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)[0]
    r = claims.renew(a, "lab", ["wi-a"], seat=A, now=T0 + timedelta(hours=1))[0]   # a move: not a fast-forward
    assert r.sha != c.sha and _remote_refs(bare) == {c.ref: r.sha}
    assert claims.release(a, "lab", ["wi-a"], seat=A) and _remote_refs(bare) == {}


def test_a_push_from_a_sha_the_ref_no_longer_holds_is_refused(remote):
    a, b, bare = remote
    c = claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)[0]
    newer = claims.renew(b, "lab", ["wi-a"], seat=A, now=T0 + timedelta(hours=1))[0]   # A's seat, another clone
    assert claims._push(a, c.ref, "", c.sha)   # the stale sha: refused, nothing deleted
    assert _remote_refs(bare) == {c.ref: newer.sha}
    assert claims.renew(a, "lab", ["wi-a"], seat=A, expect={c.ref: c.sha}) == []   # the hook's renew skips it


def test_a_ref_holding_garbage_or_another_name_reads_by_its_ref_and_can_be_broken(remote):
    a, b, bare = remote
    run_git(b.repo, "push", "-q", "origin", "HEAD:refs/claims/lab/wi-b")   # a commit with no claim.json
    c = claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)[0]
    other = claims._commit(a, claims.Claim("lab", "wi-zz", A, at="2026-12-07T10:00:00Z",
                                           lease_until="2099-01-01T00:00:00Z"))
    assert claims._push(a, "refs/claims/lab/wi-a", other, c.sha) == ""   # wi-a's ref, a payload naming wi-zz
    got = {x.item: x for x in claims.read(b)}
    assert set(got) == {"wi-a", "wi-b"} and got["wi-a"].extra["payload_names"] == "lab/wi-zz"
    assert got["wi-b"].note == "unreadable claim.json" and got["wi-b"].stale()
    assert claims.break_(b, "lab", ["wi-b"]) and set(_remote_refs(bare)) == {"refs/claims/lab/wi-a"}


def test_an_unreachable_remote_fails_closed(remote, tmp_path):
    a, _, _ = remote
    run_git(a.repo, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    for op in (lambda: claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A),
               lambda: claims.read(a), lambda: claims.release(a, "lab", None, seat=A, session=SID_A)):
        with pytest.raises(claims.ClaimError) as exc:
            op()
        assert exc.value.code == 2 and "fail closed" in str(exc.value)


def test_the_listing_is_cached_a_minute_and_a_write_clears_it(remote, monkeypatch):
    a, b, _ = remote
    claims.take(b, "lab", ["wi-b"], seat=B, session=SID_B, now=T0)
    rows, at = claims.listing(a, now=T0)
    assert [c.item for c in rows] == ["wi-b"] and at == "2026-12-07T10:00:00Z"
    with monkeypatch.context() as m:
        m.setattr(claims, "fetch", lambda st: (_ for _ in ()).throw(AssertionError("no fetch")))
        assert [c.sha for c in claims.listing(a, now=T0 + timedelta(seconds=30))[0]] == [rows[0].sha]
    assert claims.listing(a, now=T0 + timedelta(seconds=30), fresh=True)[1] == "2026-12-07T10:00:30Z"
    claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)   # a write: the cache goes
    assert not claims._cache_file(a.key()).exists()


# --- the lease, renewed by the Stop hook ---

def test_the_stop_hook_renews_its_sessions_claims_past_half_their_lease(remote, monkeypatch):
    a, _, bare = remote
    c = claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)[0]
    assert claims.due(SID_A, now=T0 + timedelta(hours=2)) == []          # 4 h left of 6
    assert claims.due(SID_B, now=T0 + timedelta(hours=4)) == []          # another session's
    assert [r["item"] for r in claims.due(SID_A, now=T0 + timedelta(hours=4))] == ["wi-a"]
    spawned = []
    monkeypatch.setattr(claims, "_now", lambda: T0 + timedelta(hours=4))
    assert claims.hook(SID_A, spawn=spawned.append) == 1 and SID_A in spawned[0][-1]
    assert claims.hook(SID_A, spawn=spawned.append) == 0 and len(spawned) == 1   # asked: not twice in RENEW_GAP
    assert claims.hook_main(SID_A) == 0
    now = _remote_refs(bare)[c.ref]
    assert now != c.sha and claims.read(a)[0].lease_until == "2026-12-07T20:00:00Z"
    assert "renew_asked" not in next(iter(claims.held().values()))   # renewed: unmarked


def test_the_hook_drops_a_claim_another_seat_took_since(remote, monkeypatch, tmp_path):
    a, b, _ = remote
    c = claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)[0]
    with monkeypatch.context() as m:   # the other machine: its own BRAIN_HOME
        m.setenv("BRAIN_HOME", str(tmp_path / "home-b"))
        claims.break_(b, "lab", ["wi-a"], now=T0 + timedelta(hours=7))
        claims.take(b, "lab", ["wi-a"], seat=B, session=SID_B, now=T0 + timedelta(hours=7))
    monkeypatch.setattr(claims, "_now", lambda: T0 + timedelta(hours=7))
    assert claims.hook(SID_A, spawn=lambda argv: None) == 1
    assert claims.hook_main(SID_A) == 1 and claims.held() == {}
    assert claims.read(a)[0].seat == B and c.ref == "refs/claims/lab/wi-a"


def test_capture_stop_asks_the_claims_hook_and_never_fails_for_it(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(claims, "hook", lambda sid: seen.append(sid) or (_ for _ in ()).throw(RuntimeError("x")))
    t = tmp_path / "t.jsonl"
    t.write_text("", encoding="utf-8")
    capture.stop({"session_id": SID_A, "transcript_path": str(t)})
    assert seen == [SID_A]


# --- the commands ---

@pytest.fixture
def seats(brain_home, monkeypatch):
    monkeypatch.setenv("BRAIN_MACHINE", "box1")
    brain_home.mkdir(parents=True, exist_ok=True)
    (brain_home / "machine.json").write_text(json.dumps({"v": 1, "name": "box1", "seats": [
        {"account": "main", "default": True}, {"account": "second"}]}), encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", SID_A)


def test_brain_claim_is_off_at_one_seat_and_says_so(git_repo, capsys):
    assert cli.main(["--root", str(git_repo), "claim", "wi-a"]) == 0
    assert "claims are off" in capsys.readouterr().out
    assert cli.main(["--root", str(git_repo), "claims", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["mode"] == "off"


def test_brain_claim_and_claims_on_two_seats(remote, seats, capsys):
    a, _, _ = remote
    root = ["--root", str(a.repo)]
    assert cli.main([*root, "claim", "wi-a", "--lot", "lot-a", "--branch", "claude/x", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["mode"] == "on" and out["claims"][0]["seat"] == "box1/claude-code/main"
    assert out["claims"][0]["session"] == SID_A
    assert cli.main([*root, "claim", "wi-zz"]) == 1 and "not in the project's graph" in capsys.readouterr().err
    assert cli.main([*root, "claims"]) == 0
    text = capsys.readouterr().out
    assert "wi-a  box1/claude-code/main  until" in text and "lot lot-a" in text
    assert cli.main([*root, "claims", "--json", "--fresh"]) == 0
    assert [c["item"] for c in json.loads(capsys.readouterr().out)["claims"]] == ["wi-a"]
    assert cli.main([*root, "claim", "--renew"]) == 0 and "renewed  repo/wi-a" in capsys.readouterr().out
    assert cli.main([*root, "claim", "--break"]) == 1   # needs an item
    assert cli.main([*root, "claim", "--release"]) == 0 and "released  repo/wi-a" in capsys.readouterr().out


def test_brain_claim_fails_closed_without_a_seat_or_a_remote(remote, seats, brain_home, capsys, tmp_path,
                                                             monkeypatch):
    a, _, _ = remote
    (brain_home / "machine.json").write_text(json.dumps({"v": 1, "name": "box1"}), encoding="utf-8")
    from brain import config
    cfg = json.loads(Path(config.config_file()).read_text(encoding="utf-8"))
    f = tmp_path / "cfg" / "config.json"
    f.parent.mkdir()
    shutil.copy(Path(config.config_file()).parent / "rules.md", f.parent / "rules.md")
    f.write_text(json.dumps({**cfg, "coordination": {"claims": "on"}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(f))
    assert cli.main(["--root", str(a.repo), "claim", "wi-a"]) == 2 and "no seat" in capsys.readouterr().err
    run_git(a.repo, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    assert cli.main(["--root", str(a.repo), "claims"]) == 2 and "fail closed" in capsys.readouterr().err


# --- the floor's rule (OW-3) ---

@pytest.mark.parametrize("refspecs, flags", [
    (["abc:refs/claims/lab/wi-a"], set()), ([":refs/claims/lab/wi-a"], set()), (["refs/claims/lab/wi-a"], {"--delete"}),
    (["HEAD:claims/lab/wi-a"], set()), (["refs/claims/*:refs/claims/*"], set()),
    (["abc:refs/claims/lab/wi-a"], {"--prune"}),
])
def test_the_floor_refuses_a_claim_ref_written_by_hand(refspecs, flags):
    from brain import floor
    hit = floor.push_refusal(refspecs, flags, "feat/x")
    assert hit and hit[0] == "claims" and "brain claim" in hit[1]
    assert floor.push_refusal(["feat/claims"], set(), "x") is None   # a branch named claims-something passes


def test_the_guard_refuses_a_claim_push_typed_in_a_session(git_repo, tmp_path, monkeypatch):
    from brain import guards
    from test_floor import config
    from test_guards import bash
    run_git(git_repo, "remote", "add", "origin", "https://code.example/ada/lab.git")
    config(tmp_path, monkeypatch, refuse=True)
    reason = bash(git_repo, "git push origin HEAD:refs/claims/lab/wi-a")
    assert reason and f"{guards.ALLOW_ENV}=floor (or floor:claims)" in reason
    assert bash(git_repo, "git push origin :refs/claims/lab/wi-a")
    assert bash(git_repo, "brain claim wi-a") is None


# --- the review's findings (packet 6a0fe2ee130e) ---

def test_a_release_with_no_item_takes_down_this_sessions_claims_only(remote):
    a, b, bare = remote
    claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)
    claims.take(b, "lab", ["wi-b"], seat=A, session=SID_B, now=T0)   # one seat, two sessions: two workers
    assert [c.item for c in claims.release(b, "lab", None, seat=A, session=SID_B)] == ["wi-b"]
    assert set(_remote_refs(bare)) == {"refs/claims/lab/wi-a"}
    assert claims.release(b, "lab", ["wi-a"], seat=A)   # named, by the seat (a coordinator's release)


def test_a_session_keeps_its_claims_when_the_account_of_its_seat_moves(remote):
    """Its Claude account given to another seat of the machine while it works (brain.seat): the same worker."""
    a, b, bare = remote
    moved = "box1/claude-code/second"
    claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)
    [again] = claims.take(a, "lab", ["wi-a"], seat=moved, session=SID_A, now=T0 + timedelta(hours=1))
    assert (again.lease_until, again.seat) == ("2026-12-07T17:00:00Z", A)   # renewed, under the seat it was taken with
    assert claims.renew(a, "lab", None, seat=moved, session=SID_A, now=T0) and claims.renew(
        a, "lab", ["wi-a"], seat=moved, session=SID_A, now=T0)
    assert claims.release(a, "lab", None, seat=moved, session=SID_A) and _remote_refs(bare) == {}


def test_a_claim_is_released_by_name_from_the_other_account_of_the_machine(remote):
    """A successor (a hand-over, a fork, a /clear) or the owner's terminal may be on the machine's other account."""
    a, _, bare = remote
    moved = "box1/claude-code/second"
    for session in (SID_B, ""):
        claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)
        with pytest.raises(claims.ClaimError):   # still another worker's: taken over by name, never by a claim
            claims.take(a, "lab", ["wi-a"], seat=moved, session=SID_B, now=T0)
        assert claims.renew(a, "lab", ["wi-a"], seat=moved, session=session, now=T0)[0].seat == A
        assert claims.release(a, "lab", ["wi-a"], seat=moved, session=session) and _remote_refs(bare) == {}


def test_a_release_refused_names_the_line_that_works(remote):
    a, _, _ = remote
    claims.take(a, "lab", ["wi-a"], seat="box1/cursor/ide", session=SID_A, now=T0)
    with pytest.raises(claims.ClaimError, match="`BRAIN_SEAT=cursor/ide brain claim wi-a --release`"):
        claims.release(a, "lab", ["wi-a"], seat=A)
    with pytest.raises(claims.ClaimError, match="brain claim --break, once its lease has run out") as exc:
        claims.release(a, "lab", ["wi-a"], seat=B)   # another machine
    assert "BRAIN_SEAT" not in str(exc.value)


@pytest.mark.parametrize("holder", ["box1/cursor/x;rm -rf .", "box1/cursor/$(id)", "box1/cur sor/ide", "box1/cursor/",
                                    "box1/cursor/ide\n"])
def test_the_line_a_refusal_names_never_carries_what_is_no_seat(holder):
    """A claim is another writer's text: only a seat goes into a command to paste."""
    said = claims._elsewhere(claims.Claim("lab", "wi-a", holder), A)
    assert said == "brain claim --break, once its lease has run out"


def test_a_lot_is_all_or_none_whatever_fails_after_its_first_item(remote, monkeypatch):
    a, _, bare = remote
    claims.take(a, "lab", ["wi-b"], seat=A, session=SID_A, now=T0)

    def down(*args, **kwargs):
        raise claims.ClaimError("the remote origin could not be read: claims fail closed", 2)
    monkeypatch.setattr(claims, "renew", down)   # wi-b is this session's: its renew fails
    with pytest.raises(claims.ClaimError) as exc:
        claims.take(a, "lab", ["wi-a", "wi-b"], seat=A, session=SID_A, now=T0)
    assert exc.value.code == 2 and set(_remote_refs(bare)) == {"refs/claims/lab/wi-b"}   # wi-a released


def test_the_lease_asked_is_the_lease_kept_and_renewed(remote, monkeypatch):
    a, _, _ = remote
    claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, lease=timedelta(hours=1), now=T0)
    assert claims.due(SID_A, now=T0 + timedelta(minutes=20)) == []
    assert claims.due(SID_A, now=T0 + timedelta(minutes=40))
    monkeypatch.setattr(claims, "_now", lambda: T0 + timedelta(minutes=40))
    assert claims.hook(SID_A, spawn=lambda argv: None) == 1 and claims.hook_main(SID_A) == 0
    assert claims.read(a)[0].lease_until == "2026-12-07T11:40:00Z"   # 1 h again, not 6
    for bad in (timedelta(0), timedelta(hours=-1)):
        with pytest.raises(claims.ClaimError):
            claims.take(a, "lab", ["wi-b"], seat=A, session=SID_A, lease=bad)


def test_a_server_refusal_fails_closed_and_is_no_lost_race(remote):
    a, _, bare = remote
    hook = bare / "hooks" / "pre-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_bytes(b"#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    with pytest.raises(claims.ClaimError) as exc:
        claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)
    assert exc.value.code == 2 and "refused" in str(exc.value)


def test_a_remote_that_is_an_option_a_public_remote_and_a_secret_note_are_refused(remote, monkeypatch, tmp_path):
    a, _, _ = remote
    for bad in ("--upload-pack=touch x", "-x", "", "a b"):
        with pytest.raises(claims.ClaimError) as exc:
            claims.Store(a.repo, bad)
        assert exc.value.code == 2
    run_git(a.repo, "remote", "set-url", "origin", "https://github.com/ada/lab.git")
    from brain import public
    monkeypatch.setattr(public, "is_public", lambda slug, cfg: slug == "ada/lab")
    with pytest.raises(claims.ClaimError) as exc:
        claims.planning_store(a.repo / "notes" / "graph")
    assert exc.value.code == 2 and "public" in str(exc.value)
    from brain import secretscan
    token = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    assert secretscan.find(token)
    with pytest.raises(claims.ClaimError) as exc:
        claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, note=f"token {token}")
    assert "secret" in str(exc.value)


@pytest.mark.parametrize("refspecs, flags, check", [   # a pattern over every branch writes the machine branches too
    (["refs/*:refs/*"], {"--prune"}, "main+claims+machines"), (["refs/x/*:refs/c*"], {"--prune"}, "claims"),
    (["refs/heads/*:refs/*"], set(), "main+claims+machines"), (["claims/lab/wi-a"], {"--delete"}, "claims"),
    (["claims/x"], set(), "claims"), (["refs/tags/*:refs/tags/*"], set(), None),
    (["r*:r*"], set(), "main+claims+machines"),
    (["x:refs/claims/lab/a", "HEAD:main"], set(), "main+claims"), (["+x:refs/claims/lab/a"], set(), "force+claims"),
    (["feat/x"], set(), None), (["refs/heads/*:refs/heads/*"], set(), "main+machines"),
])
def test_the_floor_reads_patterns_deletions_and_main_first(refspecs, flags, check):
    from brain import floor
    hit = floor.push_refusal(refspecs, flags, "feat/x")
    assert (hit[0] if hit else None) == check


def test_the_guard_refuses_a_claim_ref_written_through_the_rest_api(git_repo, tmp_path, monkeypatch):
    from brain import guards
    from test_floor import config
    from test_guards import bash
    config(tmp_path, monkeypatch, refuse=True)
    for cmd in ("gh api -X DELETE repos/ada/lab/git/refs/claims/lab/wi-a",
                "gh api repos/ada/lab/git/refs -f ref=refs/claims/lab/wi-a -f sha=abc",
                "gh api -X PATCH repos/ada/lab/git/refs/claims/lab/wi-a -F force=true"):
        reason = bash(git_repo, cmd)
        assert reason and f"{guards.ALLOW_ENV}=floor (or floor:claims)" in reason, cmd
    assert bash(git_repo, "gh api repos/ada/lab/git/refs/claims/lab/wi-a") is None   # a read


def test_a_newer_claim_is_never_rewritten_nor_broken_on_a_lease_it_cannot_read(remote):
    a, b, _ = remote
    c = claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)[0]
    newer = claims.Claim("lab", "wi-a", A, session=SID_A, at=c.at, lease_until="", v=2,
                         extra={"lease": {"hours": 6}})
    assert claims._push(a, c.ref, claims._commit(a, newer), c.sha) == ""
    for op in (lambda: claims.renew(a, "lab", ["wi-a"], seat=A), lambda: claims.break_(b, "lab", ["wi-a"])):
        with pytest.raises(claims.ClaimError) as exc:
            op()
        assert exc.value.code == 2 and "newer engine" in str(exc.value)


def test_a_git_that_hangs_or_is_missing_fails_closed(monkeypatch, tmp_path):
    import subprocess

    def hang(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], claims.GIT_TIMEOUT)
    monkeypatch.setattr(subprocess, "run", hang)
    with pytest.raises(claims.ClaimError) as exc:
        claims.git(tmp_path, "fetch")
    assert exc.value.code == 2 and "fail closed" in str(exc.value)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("git")))
    with pytest.raises(claims.ClaimError) as exc:
        claims.git(tmp_path, "fetch")
    assert exc.value.code == 2


def test_the_listing_says_stale_unknown_fields_and_keeps_its_json_keys(remote, seats, capsys):
    from brain.commands import claims as listing
    c = claims.Claim("lab", "wi-a", A, lot="l", branch="b", lease_until="2000-01-01T00:00:00Z", extra={"x": 1})
    line = listing._line(c, True, T0)
    assert line.split() == ["lab/wi-a", A, "until", "2000-01-01T00:00:00Z", "STALE", "lot", "l", "b", "unknown",
                            "fields:", "x"]
    a, _, _ = remote
    claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)
    assert cli.main(["--root", str(a.repo), "claims", "--all", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert set(out) == {"mode", "why", "remote", "read_at", "claims"}
    assert {"ref", "sha", "stale", *claims.FIELDS} <= set(out["claims"][0])
    assert cli.main(["--root", str(a.repo), "claim", "wi-b", "--json"]) == 0
    assert set(json.loads(capsys.readouterr().out)) == {"mode", "why", "action", "claims"}


# --- the second review round (fix diff 6a0fe2ee..d00fd47d) ---

def test_lifting_one_check_never_lets_the_other_through(git_repo, tmp_path, monkeypatch):
    from brain import guards
    from test_floor import config
    from test_guards import bash
    config(tmp_path, monkeypatch, refuse=True)
    for lifted, cmd in (("floor:force", "git push origin +HEAD:refs/claims/lab/wi-a"),
                        ("floor:claims", "git push origin 'refs/*:refs/*'"),
                        ("floor:claims", "git push origin HEAD:refs/claims/lab/a HEAD:main")):
        monkeypatch.setenv(guards.ALLOW_ENV, lifted)
        assert bash(git_repo, cmd), (lifted, cmd)
    monkeypatch.setenv(guards.ALLOW_ENV, "floor:force+claims")
    assert bash(git_repo, "git push origin +HEAD:refs/claims/lab/wi-a") is None


def test_the_rest_api_rule_names_claim_refs_only():
    from brain import floorguard
    for cmd in ("gh api -X DELETE repos/ada/claims/git/refs/heads/feat",
                "gh api -X DELETE repos/ada/lab/git/refs/heads/claims/x",
                "gh api repos/ada/lab/git/refs -f ref=refs/heads/feat/claims/x -f sha=abc"):
        assert floorguard._gh_write(cmd.split(), floorguard.CLAIM_REF) == "", cmd
    assert floorguard._gh_write("gh api -X DELETE repos/ada/lab/git/refs/claims%2Flab%2Fwi-a".split(),
                                floorguard.CLAIM_REF)


def test_a_lot_that_fails_keeps_what_this_session_held_before(remote):
    a, b, bare = remote
    claims.take(a, "lab", ["wi-b"], seat=A, session=SID_A, now=T0)
    claims.take(b, "lab", ["wi-c"], seat=B, session=SID_B, now=T0)
    with pytest.raises(claims.ClaimError):
        claims.take(a, "lab", ["wi-b", "wi-c"], seat=A, session=SID_A, now=T0)
    assert set(_remote_refs(bare)) == {"refs/claims/lab/wi-b", "refs/claims/lab/wi-c"}
    assert claims.read(a)[0].session == SID_A


def test_a_named_renew_keeps_the_claims_session_and_lease(remote):
    a, _, _ = remote
    claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, lease=timedelta(hours=2), now=T0)
    got = claims.renew(a, "lab", ["wi-a"], seat=A, now=T0 + timedelta(hours=1))[0]   # a coordinator, no session
    assert got.session == SID_A and got.lease_until == "2026-12-07T13:00:00Z"   # 2 h again
    assert claims.due(SID_A, now=T0 + timedelta(hours=2, minutes=30))
    with pytest.raises(claims.ClaimError) as exc:
        claims.release(a, "lab", None, seat=A, session="")   # unnamed, no session id: refused
    assert "name the items" in str(exc.value)


def test_a_partial_renew_records_what_landed(remote, monkeypatch):
    a, _, _ = remote
    claims.take(a, "lab", ["wi-a", "wi-b"], seat=A, session=SID_A, now=T0)
    real, calls = claims._push, []

    def flaky(st, ref, new, expect):
        calls.append(ref)
        if len(calls) == 2:
            raise claims.ClaimError("the remote origin is unreachable: claims fail closed", 2)
        return real(st, ref, new, expect)
    with monkeypatch.context() as m:
        m.setattr(claims, "_push", flaky)
        with pytest.raises(claims.ClaimError):
            claims.renew(a, "lab", None, seat=A, session=SID_A, now=T0 + timedelta(hours=4))
    first = calls[0]
    row = next(r for k, r in claims.held().items() if k.endswith(first))
    assert row["sha"] == next(c.sha for c in claims.read(a) if c.ref == first)


def test_a_remote_name_may_hold_a_slash_and_a_typo_under_coordination_is_refused(remote):
    a, _, _ = remote
    assert claims.Store(a.repo, "team/origin").remote == "team/origin"
    from brain import schema
    errors, _ = schema.validate("config", {"v": 1, "coordination": {"claim": "on"}})
    assert any("coordination" in e and "claim" in e for e in errors)
    errors, _ = schema.validate("config", {"v": 1, "coordination": {"claims": "on"}})
    assert not [e for e in errors if "coordination" in e]


def test_brain_claim_renew_with_no_item_renews_this_sessions_claims_only(remote, seats, capsys, monkeypatch):
    a, b, _ = remote
    claims.take(b, "lab", ["wi-b"], seat="box1/claude-code/main", session=SID_B, now=T0)
    root = ["--root", str(a.repo)]
    assert cli.main([*root, "claim", "wi-a"]) == 0
    capsys.readouterr()
    assert cli.main([*root, "claim", "--renew", "--json"]) == 0
    assert [c["item"] for c in json.loads(capsys.readouterr().out)["claims"]] == ["wi-a"]
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID")
    assert cli.main([*root, "claim", "--release"]) == 1 and "name the items" in capsys.readouterr().err


def test_a_create_that_finds_the_very_same_commit_there_is_no_creation(remote, monkeypatch):
    a, _, _ = remote
    monkeypatch.setattr(claims, "_now", lambda: T0)   # one second, one payload: the same commit sha
    c = claims.take(a, "lab", ["wi-b"], seat=A, session=SID_A, now=T0)[0]
    assert claims._push(a, c.ref, c.sha, "") == "already exists (up to date)"


# --- the release on merge (wi-brain-claims-release-on-merge) ---

MERGED = "2026-12-07T12:00:00Z"   # T0 + 2 h: the claims taken at T0 are older than the merge
WORK = "notes/graph/nodes/work.yaml"


def _all_closed(ids):
    return set(ids)


def _push_claim(st, c) -> claims.Claim:
    """A claim pushed as it is (a v2 one, a time of its own): what another engine or seat wrote."""
    c.sha = claims._commit(st, c)
    assert claims._push(st, c.ref, c.sha, "") == ""
    return c


def _garbage_claim(st, ref: str) -> None:
    """A claim ref whose claim.json is no JSON: the remote answering garbage."""
    blob = claims.git(st.repo, "hash-object", "-w", "--stdin", data="not json {").stdout.strip()
    tree = claims.git(st.repo, "mktree", data=f"100644 blob {blob}\tclaim.json\n").stdout.strip()
    commit = claims.git(st.repo, "commit-tree", tree, "-m", "garbage").stdout.strip()
    run_git(st.repo, "push", "-q", "origin", f"{commit}:{ref}")


def _close_on_main(repo, *ids, status="done") -> str:
    """The items closed in a commit pushed to origin's main, origin/main fetched: their close merged. Its sha."""
    f = repo / WORK
    text = f.read_text(encoding="utf-8")
    for i in ids:
        text = text.replace(f"{{id: {i}, type: WorkItem, status: todo", f"{{id: {i}, type: WorkItem, status: {status}")
    f.write_text(text, encoding="utf-8")
    run_git(repo, "commit", "-q", "--allow-empty", "-am", f"close {' '.join(ids) or 'nothing'}")
    run_git(repo, "push", "-q", "origin", "HEAD:main")
    run_git(repo, "fetch", "-q", "origin")
    return run_git(repo, "rev-parse", "HEAD").strip()


def test_the_merge_releases_another_seats_live_claim_of_a_closed_item_and_no_other(remote):
    a, b, bare = remote
    claims.take(a, "lab", ["wi-a"], seat=A, lot="lot-a", session=SID_A, branch="claude/x", now=T0)
    claims.take(a, "lab", ["wi-b"], seat=A, session=SID_A, branch="claude/x", now=T0)   # a lot: one branch
    assert any(k.endswith(" refs/claims/lab/wi-a") for k in claims.held())
    done, kept = claims.on_merge(b, "lab", merged_at=MERGED, where="on main", closed=lambda ids: {"wi-a"} & set(ids))
    assert [(c.item, c.seat) for c in done] == [("wi-a", A)]   # seat B's machine; the lease still runs
    assert [(c.item, why) for c, why in kept] == [
        ("wi-b", "its item is not closed on main: released once the PR that closes it merges")]
    assert list(_remote_refs(bare)) == ["refs/claims/lab/wi-b"]
    assert not any(k.endswith(" refs/claims/lab/wi-a") for k in claims.held())   # this machine's record follows
    assert claims.on_merge(b, "lab", merged_at=MERGED, where="on main", closed=_all_closed, items=["wi-a"]) == ([], [])


def test_the_project_bounds_the_release(remote):
    a, b, bare = remote
    claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)
    claims.take(a, "web", ["wi-a"], seat=A, session=SID_A, now=T0)   # another project, the same item id
    done, _ = claims.on_merge(b, "lab", merged_at=MERGED, where="on main", closed=_all_closed)
    assert [c.ref for c in done] == ["refs/claims/lab/wi-a"]
    assert list(_remote_refs(bare)) == ["refs/claims/web/wi-a"]


def test_a_claim_after_the_merge_or_of_a_newer_engine_stays_and_the_plan_deletes_nothing(remote):
    a, b, bare = remote
    claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0 + timedelta(hours=3))
    _push_claim(a, claims.Claim("lab", "wi-b", A, at=claims.iso(T0), lease_until=claims.iso(T0), v=2))
    claims.take(a, "web", ["wi-a"], seat=A, session=SID_A, now=T0)
    done, kept = claims.on_merge(b, "lab", merged_at=MERGED, where="on main", closed=_all_closed)
    assert done == [] and len(_remote_refs(bare)) == 3
    why = dict((c.item, w) for c, w in kept)
    assert why["wi-a"] == "taken 2026-12-07T13:00:00Z, after the merge (2026-12-07T12:00:00Z): another piece of work"
    assert why["wi-b"] == "claim/v2, written by a newer engine: brain update"
    done, kept = claims.on_merge(b, "web", merged_at=MERGED, where="on main", closed=_all_closed, write=False)
    assert [c.item for c in done] == ["wi-a"] and kept == [] and len(_remote_refs(bare)) == 3   # the plan


def test_a_claim_renewed_meanwhile_goes_from_its_new_sha_and_one_moved_otherwise_stays(remote, monkeypatch):
    a, b, bare = remote
    taken = claims.take(a, "lab", ["wi-a", "wi-b"], seat=A, session=SID_A, now=T0)
    stale = claims.read(b)
    claims.renew(a, "lab", ["wi-a"], seat=A, now=T0 + timedelta(hours=4))   # the Stop hook: a new sha, the same at
    real, calls = claims.read, []

    def read(st):
        calls.append(1)
        rows = [claims.Claim(**{**c.__dict__}) for c in (stale if len(calls) == 1 else real(st))]
        for c in rows:
            if c.item == "wi-b":
                c.sha = taken[0].sha   # wi-b reads at a sha it never held: no renewal explains it
        return rows
    monkeypatch.setattr(claims, "read", read)
    done, kept = claims.on_merge(b, "lab", merged_at=MERGED, where="on main", closed=_all_closed)
    assert [c.item for c in done] == ["wi-a"]
    assert [c.item for c, _ in kept] == ["wi-b"] and kept[0][1].startswith("not released (")
    assert list(_remote_refs(bare)) == ["refs/claims/lab/wi-b"]


def test_garbage_a_hung_push_and_an_unreadable_merge_time_never_release_wrongly(remote, monkeypatch):
    a, b, bare = remote
    _garbage_claim(a, "refs/claims/web/wi-a")
    done, kept = claims.on_merge(b, "web", merged_at=MERGED, where="on main", closed=_all_closed)
    assert done == [] and "cannot be read" in kept[0][1]   # its time unknown: never taken for one before the merge
    with pytest.raises(claims.ClaimError) as exc:
        claims.on_merge(b, "lab", merged_at="junk", where="on main", closed=_all_closed)
    assert exc.value.code == 2
    claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)

    def hung(*args, **kw):
        raise claims.ClaimError("git push did not answer in 30 s (the remote unreachable?): claims fail closed", 2)
    monkeypatch.setattr(claims, "_push", hung)
    done, kept = claims.on_merge(b, "lab", merged_at=MERGED, where="on main", closed=_all_closed)
    assert done == [] and "did not answer" in kept[0][1] and "refs/claims/lab/wi-a" in _remote_refs(bare)


def test_closed_at_reads_the_graph_a_commit_holds(remote):
    a, _, _ = remote
    store = a.repo / "notes" / "graph"
    before = run_git(a.repo, "rev-parse", "HEAD").strip()
    assert claims.default_ref(a.repo) == "origin/main"
    first = _close_on_main(a.repo, "wi-a")
    (store / "nodes" / "bad.yaml").write_text("{: [ not yaml", encoding="utf-8")   # a file that is not YAML: skipped
    (store / "nodes" / "old").mkdir()   # a subfolder: the engine's graph never reads it, nor does closed_at
    (store / "nodes" / "old" / "copy.yaml").write_text("- {id: wi-zz, type: WorkItem, status: done}\n", encoding="utf-8")
    run_git(a.repo, "add", "-A")
    second = _close_on_main(a.repo, "wi-b", status="dropped")
    ids = ["wi-a", "wi-b", "wi-zz"]
    assert claims.closed_at(a.repo, before, store, ids) == set()
    assert claims.closed_at(a.repo, first, store, ids) == {"wi-a"}
    assert claims.closed_at(a.repo, second, store, ids) == {"wi-a", "wi-b"}
    assert claims.closed_at(a.repo, "origin/main", store, ids) == {"wi-a", "wi-b"}
    for ref, where in (("no-such-ref", a.repo), (second, a.repo.parent)):
        with pytest.raises(claims.ClaimError) as exc:
            claims.closed_at(a.repo, ref, store if where == a.repo else where, ids)
        assert exc.value.code == 2


def test_release_on_merge_is_silent_off_public_or_out_of_git_and_says_a_remote_down_or_slow(remote, tmp_path,
                                                                                             monkeypatch):
    a, _, bare = remote
    store = a.repo / "notes" / "graph"
    on, off = {"coordination": {"claims": "on"}}, {"coordination": {"claims": "off"}}
    claims.take(a, "repo", ["wi-a"], seat=A, lot="lot-a", session=SID_A, now=T0)
    first = run_git(a.repo, "rev-parse", "HEAD").strip()
    _close_on_main(a.repo, "wi-a")
    kw = {"merged_at": MERGED, "items": ["wi-a"], "cfg_data": on}
    assert claims.release_on_merge(store, "repo", **{**kw, "cfg_data": off}) == []
    assert claims.release_on_merge(tmp_path, "repo", **kw) == []   # no git checkout: no claim lives there
    assert claims.release_on_merge(store, "repo", write=False, **kw) == [f"claim: to release repo/wi-a ({A}, lot lot-a)"]
    assert claims.release_on_merge(store, "repo", at_ref=first, **kw) == [
        f"claim: kept repo/wi-a ({A}): its item is not closed on {first[:8]}: released once the PR that closes it "
        "merges"]
    line, = claims.release_on_merge(store, "repo", **{**kw, "merged_at": ""})   # garbage from the PR: said
    assert line.startswith("claim: not released (the merge's time") and "brain claim wi-a --break" in line
    from brain import public
    with monkeypatch.context() as m:
        m.setattr(public, "is_public", lambda slug, cfg: True)
        assert claims.release_on_merge(store, "repo", **kw) == []   # a public remote: no claim can live there
    real_run = claims.subprocess.run

    def slow(cmd, *args, **kws):
        if "fetch" in cmd:
            raise claims.subprocess.TimeoutExpired(cmd, kws.get("timeout") or 1)
        return real_run(cmd, *args, **kws)
    with monkeypatch.context() as m:
        m.setattr(claims.subprocess, "run", slow)
        line, = claims.release_on_merge(store, "repo", **kw)
        assert "did not answer" in line and "brain claim wi-a --break" in line
    assert claims.release_on_merge(store, "repo", **kw) == [f"claim: released repo/wi-a ({A}, lot lot-a)"]
    assert _remote_refs(bare) == {}
    claims.take(a, "repo", ["wi-a"], seat=A, session=SID_A, now=T0)
    run_git(a.repo, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    line, = claims.release_on_merge(store, "repo", **kw)
    assert line.startswith("claim: not released (") and "fail closed" in line


def _closable(repo) -> None:
    """The planning repo's store with a schema and a journal: what brain close writes into."""
    (repo / "notes" / "graph" / "schema.yaml").write_text(
        "node_types: [WorkItem]\nedge_types: [part_of]\nstatuses: [todo, doing, done, dropped]\n", encoding="utf-8")
    (repo / "notes" / "journal.md").write_text("# Journal\n\n## 2026-12-06 — Start\n\n- began\n", encoding="utf-8")


def _merged_pr(monkeypatch, branch="claude/x", oid=""):
    from brain import closing
    monkeypatch.setattr(closing, "fetch_pr", lambda d, n: {
        "number": n, "title": "A lands", "body": "", "state": "MERGED", "mergedAt": MERGED, "headRefName": branch,
        "headRefOid": oid, "files": []})


def test_brain_close_releases_the_claim_once_the_close_is_on_main_between_journal_and_tidy(remote, seats,
                                                                                          monkeypatch, capsys):
    a, b, bare = remote
    _closable(a.repo)
    run_git(a.repo, "branch", "claude/x")   # the PR's head, merged: tidy removes it after the claim's step
    _merged_pr(monkeypatch, oid=run_git(a.repo, "rev-parse", "HEAD").strip())
    claims.take(b, "repo", ["wi-a"], seat=B, session=SID_B, branch="claude/x", now=T0)   # the other machine's
    claims.take(b, "repo", ["wi-b"], seat=B, session=SID_B, branch="claude/x", now=T0)
    base = ["--root", str(a.repo), "close", "wi-a", "--pr", "repo #7", "--repo-dir", str(a.repo)]
    assert cli.main([*base, "--no-tidy"]) == 0
    assert f"claim: kept repo/wi-a ({B}): its item is not closed on origin/main" in capsys.readouterr().out
    assert cli.main([*base, "--write"]) == 0   # the close is written here, not on main yet: the claim stays
    out = capsys.readouterr().out.splitlines()
    steps = [ln.split(":")[0] for ln in out if ln.startswith(("closed:", "journal:", "claim:", "tidy:"))]
    assert steps[:4] == ["closed", "journal", "claim", "tidy"], out
    assert len(_remote_refs(bare)) == 2
    _close_on_main(a.repo)   # the close's PR merged, main pulled
    assert cli.main([*base, "--no-tidy", "--json"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["claims"] == [f"claim: to release repo/wi-a ({B})"] and plan["status"] == "done"
    assert cli.main([*base, "--no-tidy", "--write"]) == 0   # run again: the item already done, its claim goes
    out = capsys.readouterr().out
    assert f"claim: released repo/wi-a ({B})" in out
    assert list(_remote_refs(bare)) == ["refs/claims/repo/wi-b"]   # only the item closed: never its branch's others


def test_brain_close_writes_everything_else_when_the_remote_is_down(remote, seats, monkeypatch, capsys, tmp_path):
    a, _, _ = remote
    _closable(a.repo)
    run_git(a.repo, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    _merged_pr(monkeypatch)
    assert cli.main(["--root", str(a.repo), "close", "wi-a", "--pr", "repo #7", "--repo-dir", str(a.repo),
                     "--no-tidy", "--write"]) == 0
    out = capsys.readouterr().out
    assert "closed: wi-a" in out and "journal: " in out and "claim: not released (" in out
    assert "status: done" in (a.repo / WORK).read_text(encoding="utf-8")


def test_brain_close_says_nothing_of_claims_when_they_are_off(git_repo, monkeypatch, capsys):
    _closable(git_repo)
    _merged_pr(monkeypatch)
    assert cli.main(["--root", str(git_repo), "close", "wi-a", "--pr", "repo #7", "--repo-dir", str(git_repo),
                     "--no-tidy", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["claims"] == []


def test_the_merger_releases_the_claims_of_the_items_its_merge_closed(remote, seats, monkeypatch):
    from types import SimpleNamespace

    from brain import projects, ship
    a, b, bare = remote
    claims.take(b, "repo", ["wi-a", "wi-b"], seat=B, session=SID_B, branch="claude/x", now=T0)
    reg = {"repo": SimpleNamespace(name="repo", stores=[a.repo / "notes" / "graph"], root=a.repo)}
    monkeypatch.setattr(projects, "load", lambda root=None: reg)
    sha = _close_on_main(a.repo, "wi-a")
    assert ship.default_release(a.repo, MERGED, sha) == [
        f"claim: released repo/wi-a ({B})",
        f"claim: kept repo/wi-b ({B}): its item is not closed by the merge {sha[:8]}: released once the PR that "
        "closes it merges"]
    assert list(_remote_refs(bare)) == ["refs/claims/repo/wi-b"]
    claims.take(b, "repo", ["wi-a"], seat=B, session=SID_B, now=T0)   # wi-a, done on main, claimed to reopen it
    later = _close_on_main(a.repo)   # another merge, closing nothing
    assert ship.default_release(a.repo, MERGED, later) == [
        f"claim: kept repo/wi-a ({B}): its item is not closed by the merge {later[:8]}: released once the PR that "
        "closes it merges",
        f"claim: kept repo/wi-b ({B}): its item is not closed by the merge {later[:8]}: released once the PR that "
        "closes it merges"]
    assert len(_remote_refs(bare)) == 2
    assert ship.default_release(a.repo, MERGED, "") == []   # no merge commit: nothing read


def test_the_release_lines_of_the_docs_and_the_procedure_pass_the_real_parser():
    pkg = Path(cli.__file__).resolve().parent
    readme = (pkg.parents[1] / "README.md").read_text(encoding="utf-8")
    skill = (pkg / "procedures" / "close-item" / "SKILL.md").read_text(encoding="utf-8")
    lines = {'brain close ID --pr "repo #N" --write': readme, "brain claim ITEM --break": readme,
             "brain claim <id>\n  --break": skill, "brain ship --run": readme}
    p = cli.build_parser()
    for line, text in lines.items():
        assert line in text, line
        words = line.replace("\n", " ").replace("<id>", "wi-a").replace("ITEM", "wi-a").replace("ID", "wi-a").split()
        words = [w for w in words if w] if '"' not in line else ["close", "wi-a", "--pr", "repo #7", "--write"]
        p.parse_args(words[1:] if words[0] == "brain" else words)


# --- a claim gone from the remote ---

def _broken_elsewhere(remote, monkeypatch, tmp_path):
    a, b, _ = remote
    claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)
    with monkeypatch.context() as m:
        m.setenv("BRAIN_HOME", str(tmp_path / "home-b"))
        claims.break_(b, "lab", ["wi-a"], now=T0 + timedelta(hours=7))
    return a


def test_the_hook_drops_a_claim_gone_from_the_remote_without_an_error(remote, monkeypatch, tmp_path):
    _broken_elsewhere(remote, monkeypatch, tmp_path)
    monkeypatch.setattr(claims, "_now", lambda: T0 + timedelta(hours=7))
    said = []
    monkeypatch.setattr(claims, "_log", said.append)
    assert claims.hook(SID_A, spawn=lambda argv: None) == 1
    assert claims.hook_main(SID_A) == 0 and claims.held() == {} and said == []


def test_a_release_by_name_of_a_claim_already_gone_is_done_and_a_typo_is_not(remote, monkeypatch, tmp_path):
    a = _broken_elsewhere(remote, monkeypatch, tmp_path)
    claims.take(a, "lab", ["wi-b"], seat=A, session=SID_A, now=T0)
    assert [c.item for c in claims.release(a, "lab", ["wi-a", "wi-b"], seat=A)] == ["wi-b"]
    assert claims.held() == {} and claims.read(a) == []
    with pytest.raises(claims.ClaimError, match="wi-a is not claimed"):   # no record of it any more: a name to check
        claims.release(a, "lab", ["wi-a"], seat=A)


def test_a_claim_gone_between_the_read_and_the_push_is_released(remote, monkeypatch):
    a, _, _ = remote
    c = claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, now=T0)[0]
    push = claims._push

    def late(st, ref, new, expect):
        push(st, ref, new, expect)
        return "stale info"
    monkeypatch.setattr(claims, "_push", late)
    assert [x.ref for x in claims.release(a, "lab", ["wi-a"], seat=A)] == [c.ref] and claims.held() == {}
