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


@pytest.mark.parametrize("refspecs, flags, check", [
    (["refs/*:refs/*"], {"--prune"}, "main+claims"), (["refs/x/*:refs/c*"], {"--prune"}, "claims"),
    (["refs/heads/*:refs/*"], set(), "main+claims"), (["claims/lab/wi-a"], {"--delete"}, "claims"),
    (["claims/x"], set(), "claims"), (["refs/tags/*:refs/tags/*"], set(), None), (["r*:r*"], set(), "main+claims"),
    (["x:refs/claims/lab/a", "HEAD:main"], set(), "main+claims"), (["+x:refs/claims/lab/a"], set(), "force+claims"),
    (["feat/x"], set(), None), (["refs/heads/*:refs/heads/*"], set(), "main"),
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


def _garbage_claim(st, bare, ref: str) -> None:
    """A claim ref whose claim.json is no JSON: the remote answering garbage."""
    blob = claims.git(st.repo, "hash-object", "-w", "--stdin", data="not json {").stdout.strip()
    tree = claims.git(st.repo, "mktree", data=f"100644 blob {blob}\tclaim.json\n").stdout.strip()
    commit = claims.git(st.repo, "commit-tree", tree, "-m", "garbage").stdout.strip()
    run_git(st.repo, "push", "-q", "origin", f"{commit}:{ref}")


def test_the_merge_releases_another_seats_live_claim_and_no_other(remote):
    a, b, bare = remote
    claims.take(a, "lab", ["wi-a"], seat=A, lot="lot-a", session=SID_A, branch="claude/x", now=T0)
    claims.take(a, "lab", ["wi-b"], seat=A, session=SID_A, branch="claude/y", now=T0)
    assert any(k.endswith(" refs/claims/lab/wi-a") for k in claims.held())
    done, kept = claims.on_merge(b, "lab", merged_at=MERGED, items=["wi-a"])   # seat B's machine; the lease runs
    assert [(c.item, c.seat) for c in done] == [("wi-a", A)] and kept == []
    assert list(_remote_refs(bare)) == ["refs/claims/lab/wi-b"]
    assert not any(k.endswith(" refs/claims/lab/wi-a") for k in claims.held())   # this machine's record follows
    assert claims.on_merge(b, "lab", merged_at=MERGED, items=["wi-a"]) == ([], [])   # gone: nothing, no error
    assert claims.on_merge(b, "lab", merged_at=MERGED) == ([], [])   # nothing named: nothing read


def test_the_merged_branch_picks_its_claims_and_the_project_bounds_them(remote):
    a, b, bare = remote
    claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, branch="claude/x", now=T0)
    claims.take(a, "lab", ["wi-b"], seat=A, session=SID_A, branch="claude/y", now=T0)
    claims.take(a, "web", ["wi-a"], seat=A, session=SID_A, branch="claude/x", now=T0)   # another project, same branch
    done, _ = claims.on_merge(b, "lab", merged_at=MERGED, branch="claude/x")
    assert [c.ref for c in done] == ["refs/claims/lab/wi-a"]
    assert sorted(_remote_refs(bare)) == ["refs/claims/lab/wi-b", "refs/claims/web/wi-a"]


def test_a_claim_taken_after_the_merge_stays_and_the_plan_deletes_nothing(remote):
    a, b, bare = remote
    claims.take(a, "lab", ["wi-a"], seat=A, session=SID_A, branch="claude/x", now=T0 + timedelta(hours=3))
    claims.take(a, "lab", ["wi-b"], seat=A, session=SID_A, branch="claude/x", now=T0)
    done, kept = claims.on_merge(b, "lab", merged_at=MERGED, branch="claude/x", write=False)
    assert [c.item for c in done] == ["wi-b"] and len(_remote_refs(bare)) == 2   # the plan: listed, kept
    assert [c.item for c, _ in kept] == ["wi-a"] and "after the merge (2026-12-07T12:00:00Z)" in kept[0][1]
    done, kept = claims.on_merge(b, "lab", merged_at=MERGED, branch="claude/x")
    assert [c.item for c in done] == ["wi-b"] and list(_remote_refs(bare)) == ["refs/claims/lab/wi-a"]


def test_a_claim_that_moved_meanwhile_or_reads_as_garbage_is_kept_and_the_others_go(remote, monkeypatch):
    a, b, bare = remote
    taken = claims.take(a, "lab", ["wi-a", "wi-b"], seat=A, session=SID_A, now=T0)
    _garbage_claim(a, bare, "refs/claims/web/wi-a")
    real = claims.read

    def moved(st):   # wi-a renewed by its seat between the read and the delete: the read holds its old sha
        rows = real(st)
        for c in rows:
            if c.item == "wi-a" and c.project == "lab":
                c.sha = taken[1].sha
        return rows
    monkeypatch.setattr(claims, "read", moved)
    done, kept = claims.on_merge(b, "lab", merged_at=MERGED, items=["wi-a", "wi-b"])
    assert [c.item for c in done] == ["wi-b"]
    assert [c.item for c, _ in kept] == ["wi-a"] and kept[0][1].startswith("not released (")
    monkeypatch.setattr(claims, "read", real)
    done, kept = claims.on_merge(b, "web", merged_at=MERGED, items=["wi-a"])
    assert done == [] and "cannot be read" in kept[0][1]   # its time unknown: never taken for one before the merge
    with pytest.raises(claims.ClaimError) as exc:
        claims.on_merge(b, "lab", merged_at="junk", items=["wi-a"])
    assert exc.value.code == 2


def test_release_on_merge_is_silent_off_and_says_a_remote_down_slow_or_refusing(remote, tmp_path, monkeypatch):
    a, _, bare = remote
    store = a.repo / "notes" / "graph"
    on, off = {"coordination": {"claims": "on"}}, {"coordination": {"claims": "off"}}
    claims.take(a, "repo", ["wi-a"], seat=A, lot="lot-a", session=SID_A, now=T0)
    assert claims.release_on_merge(store, "repo", merged_at=MERGED, items=["wi-a"], cfg_data=off) == []
    assert claims.release_on_merge(store, "repo", merged_at=MERGED, items=["wi-a"], write=False, cfg_data=on) == [
        f"claim: to release repo/wi-a ({A}, lot lot-a)"]
    assert claims.release_on_merge(store, "repo", merged_at="", items=["wi-a"], cfg_data=on)[0].startswith(
        "claim: not released (the merge's time")   # garbage from the PR: said, never raised
    assert claims.release_on_merge(store, "repo", merged_at=MERGED, items=["wi-a"], cfg_data=on) == [
        f"claim: released repo/wi-a ({A}, lot lot-a)"]
    assert _remote_refs(bare) == {}
    real_run = claims.subprocess.run

    def slow(cmd, *args, **kw):
        if "fetch" in cmd:
            raise claims.subprocess.TimeoutExpired(cmd, kw.get("timeout") or 1)
        return real_run(cmd, *args, **kw)
    monkeypatch.setattr(claims.subprocess, "run", slow)
    line, = claims.release_on_merge(store, "repo", merged_at=MERGED, items=["wi-a"], cfg_data=on)
    assert "did not answer" in line and "brain claim --break" in line
    monkeypatch.setattr(claims.subprocess, "run", real_run)
    run_git(a.repo, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    line, = claims.release_on_merge(store, "repo", merged_at=MERGED, items=["wi-a"], cfg_data=on)
    assert line.startswith("claim: not released (") and "fail closed" in line


def _closable(repo) -> None:
    """The planning repo's store with a schema and a journal: what brain close writes into."""
    (repo / "notes" / "graph" / "schema.yaml").write_text(
        "node_types: [WorkItem]\nedge_types: [part_of]\nstatuses: [todo, doing, done, dropped]\n", encoding="utf-8")
    (repo / "notes" / "journal.md").write_text("# Journal\n\n## 2026-12-06 — Start\n\n- began\n", encoding="utf-8")


def _merged_pr(monkeypatch, branch="claude/x"):
    from brain import closing
    monkeypatch.setattr(closing, "fetch_pr", lambda d, n: {
        "number": n, "title": "A lands", "body": "", "state": "MERGED", "mergedAt": MERGED, "headRefName": branch,
        "files": []})


def test_brain_close_releases_the_items_claim_between_its_journal_line_and_tidy(remote, seats, monkeypatch, capsys):
    a, b, bare = remote
    _closable(a.repo)
    claims.take(b, "repo", ["wi-a"], seat=B, session=SID_B, branch="claude/x", now=T0)   # the other machine's
    claims.take(b, "repo", ["wi-b"], seat=B, session=SID_B, branch="claude/x", now=T0)
    _merged_pr(monkeypatch)
    base = ["--root", str(a.repo), "close", "wi-a", "--pr", "repo #7", "--repo-dir", str(a.repo)]
    assert cli.main(base) == 0
    assert f"claim: to release repo/wi-a ({B})" in capsys.readouterr().out
    assert len(_remote_refs(bare)) == 2   # the plan deletes nothing
    assert cli.main([*base, "--write"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert list(_remote_refs(bare)) == ["refs/claims/repo/wi-b"]   # only the item closed: never its branch's others
    at = [i for i, ln in enumerate(out) if ln.startswith(("closed:", "journal:", "claim:", "tidy:", "no local"))]
    assert [out[i].split(":")[0].split(" ")[0] for i in at][:3] == ["closed", "journal", "claim"], out
    assert out[at[2]] == f"claim: released repo/wi-a ({B})"


def test_brain_close_writes_everything_else_when_the_remote_is_down(remote, seats, monkeypatch, capsys, tmp_path):
    a, _, _ = remote
    _closable(a.repo)
    run_git(a.repo, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    _merged_pr(monkeypatch)
    assert cli.main(["--root", str(a.repo), "close", "wi-a", "--pr", "repo #7", "--repo-dir", str(a.repo),
                     "--no-tidy", "--write"]) == 0
    out = capsys.readouterr().out
    assert "closed: wi-a" in out and "journal: " in out and "claim: not released (" in out
    assert "status: done" in (a.repo / "notes" / "graph" / "nodes" / "work.yaml").read_text(encoding="utf-8")


def test_brain_close_says_nothing_of_claims_when_they_are_off(git_repo, monkeypatch, capsys):
    _closable(git_repo)
    _merged_pr(monkeypatch)
    assert cli.main(["--root", str(git_repo), "close", "wi-a", "--pr", "repo #7", "--repo-dir", str(git_repo),
                     "--no-tidy", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["claims"] == []
