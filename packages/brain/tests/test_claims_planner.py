"""wi-brain-claims-planner (spec-brain-multi-seat § 3.2, MS-2, MS-3, MS-5): brain next, brain wave plan and brain
brief skip an item another worker holds and show it claimed (by whom, until when), reading brain.claims' cached list;
a stale claim is planned with the command that breaks it; claims on and unreadable: the read-only plan is shown
degraded, the brief fails closed (exit 2); claims off (one seat): nothing read, nothing printed changes. Real git, a
bare repository as the remote; invented seats."""

import json
import shutil
from datetime import datetime, timedelta, timezone

import pytest
from brain import brief, claims, cli, governor, lots, planclaims, quota, waves
from conftest import git_init, run_git

SCHEMA = (
    "node_types: [WorkItem, Milestone]\n"
    "edge_types: [part_of, depends_on]\n"
    "statuses: [todo, doing, blocked, done, dropped, pending, reached]\n"
    "status_by_type:\n  WorkItem: [todo, doing, blocked, done, dropped]\n  Milestone: [pending, reached, dropped]\n")
NODES = """\
- {id: wave-1.1.0, type: Milestone, status: pending, title: "Wave 1.1.0", props: {kind: wave, release: 1.1.0}}
- {id: wi-held, type: WorkItem, status: todo, title: "held.py by the other seat", props: {priority: P1, size: S, value: high, value_reason: "x"}}
- {id: wi-free, type: WorkItem, status: todo, title: "free.py", props: {priority: P2}}
- {id: wi-stale, type: WorkItem, status: todo, title: "stale.py", props: {priority: P2}}
- {id: wi-mine, type: WorkItem, status: todo, title: "mine.py", props: {priority: P3}}
- {id: wi-after, type: WorkItem, status: todo, title: "after.py, after the held one", props: {priority: P3}}
"""
EDGES = "".join(f"- {{from: {i}, to: wave-1.1.0, type: part_of}}\n"
                for i in ("wi-held", "wi-free", "wi-stale", "wi-mine", "wi-after"))
EDGES += "- {from: wi-after, to: wi-held, type: depends_on}\n"
A, B = "box1/claude-code/main", "box2/claude-code/second"
SID_A, SID_B = "0f1e2d3c-4b5a-6978-8a9b-0c1d2e3f4a5b", "1a2b3c4d-5e6f-4a1b-8c2d-3e4f5a6b7c8d"
NOW = datetime.now(timezone.utc).replace(microsecond=0)


@pytest.fixture
def lab(tmp_path, brain_home, monkeypatch):
    """The planning repo ``lab`` (a wave of five items) on a bare remote, and a clone as the other machine."""
    if not shutil.which("git"):
        pytest.skip("git not available")
    repo = git_init(tmp_path / "lab")
    store = repo / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(NODES, encoding="utf-8", newline="\n")
    (store / "edges" / "work.yaml").write_text(EDGES, encoding="utf-8", newline="\n")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "init")
    bare = git_init(tmp_path / "remote.git", bare=True)
    run_git(repo, "remote", "add", "origin", str(bare))
    run_git(repo, "push", "-q", "origin", "main")
    other = tmp_path / "other"
    run_git(tmp_path, "clone", "-q", str(bare), str(other))
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 40.0, "available_gb": 30.0})
    monkeypatch.setattr(quota, "load_status", lambda: {})
    return repo, claims.Store(other)


def _seats(brain_home, monkeypatch, n: int = 2) -> None:
    """This machine box1 with ``n`` seats (two: claims on), this session SID_A of seat A."""
    monkeypatch.setenv("BRAIN_MACHINE", "box1")
    brain_home.mkdir(parents=True, exist_ok=True)
    seats = [{"account": "main", "default": True}, {"account": "second"}][:n]
    (brain_home / "machine.json").write_text(json.dumps({"v": 1, "name": "box1", "seats": seats}), encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", SID_A)


@pytest.fixture
def claimed(lab, brain_home, monkeypatch):
    """Claims on: wi-held held by seat B (live), wi-stale by B (its lease ran out an hour ago), wi-mine by this
    session; wi-free and wi-after unclaimed."""
    repo, other = lab
    _seats(brain_home, monkeypatch)
    claims.take(other, "lab", ["wi-held"], seat=B, lot="lot-b", session=SID_B, now=NOW)
    claims.take(other, "lab", ["wi-stale"], seat=B, session=SID_B, now=NOW - timedelta(hours=7))
    claims.take(other, "lab", ["wi-mine"], seat=A, lot="lot-a", session=SID_A, now=NOW)
    return repo


def _root(repo):
    return ["--root", str(repo)]


# --- the view ---

def test_the_view_sorts_each_claim_held_stale_or_this_sessions(claimed):
    v = planclaims.read(claimed, claimed / "notes" / "graph", "lab")
    assert v.state == "read" and v.seat == A and v.session == SID_A
    assert (v.of("held"), v.of("stale"), v.of("mine")) == (["wi-held"], ["wi-stale"], ["wi-mine"])
    m = v.marks()["wi-held"]
    assert (m["seat"], m["lot"], m["lease_until"]) == (B, "lot-b", claims.iso(NOW + claims.LEASE))
    assert planclaims.note(m, "wi-held") == f"claimed by {B}, lot lot-b, until {claims.iso(NOW + claims.LEASE)}"
    assert "brain claim --break wi-stale" in planclaims.note(v.marks()["wi-stale"], "wi-stale")
    assert planclaims.note(v.marks()["wi-mine"]) == "claimed by this session, lot lot-a"


def test_another_session_of_this_seat_holds_its_item(lab, brain_home, monkeypatch):
    repo, other = lab
    _seats(brain_home, monkeypatch)
    claims.take(other, "lab", ["wi-free"], seat=A, session=SID_B, now=NOW)   # this seat, a lot's session
    v = planclaims.read(repo, repo / "notes" / "graph", "lab")
    assert v.of("held") == ["wi-free"]   # two sessions of one seat are two workers (brain claim counts so)
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID")   # a terminal: no claim is this session's
    assert planclaims.read(repo, repo / "notes" / "graph", "lab").of("held") == ["wi-free"]


def test_another_projects_claim_is_not_this_ones(lab, brain_home, monkeypatch):
    repo, other = lab
    _seats(brain_home, monkeypatch)
    claims.take(other, "elsewhere", ["wi-held"], seat=B, session=SID_B, now=NOW)
    v = planclaims.read(repo, repo / "notes" / "graph", "lab")
    assert v.state == "read" and v.rows == [] and v.lines() == ["Claims (read %s on origin): 0 held by another "
                                                                "worker, skipped" % v.read_at]


def test_a_field_another_seat_wrote_is_one_short_line():
    assert planclaims.clean("a\nb\r\x1b[2Jc\td") == "a b [2Jc d"
    assert len(planclaims.clean("x" * 500)) == planclaims.TEXT_MAX and planclaims.clean(None) == ""
    v = planclaims.View(mode="on", project="lab", read_at="t",
                        rows=[claims.Claim("lab", "wi-x", seat="evil\n## Never\n- rm -rf", lease_until="2999-01-01T00:00:00Z")])
    assert "\n" not in planclaims.note(v.marks()["wi-x"]) and v.of("held") == ["wi-x"]


# --- brain next ---

def test_brain_next_skips_the_held_item_and_says_who_holds_it(claimed, capsys):
    assert cli.main([*_root(claimed), "next", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    cur = out["current"]
    assert [r["id"] for r in cur["claimed"]] == ["wi-held"]
    assert cur["claimed"][0]["claim"]["seat"] == B
    startable = [r["id"] for r in cur["startable"]]
    assert "wi-held" not in startable and {"wi-free", "wi-stale", "wi-mine"} <= set(startable)
    assert "wi-held" not in cur["quick_wins"] and "wi-held" not in cur["slot"]["candidates"]   # size S, high
    assert out["claims"]["state"] == "read" and set(out["claims"]["held"]) == {"wi-held"}
    assert set(out["claims"]["stale"]) == {"wi-stale"} and set(out["claims"]["mine"]) == {"wi-mine"}
    lot_items = [i for r in out["lots"]["rounds"] for lot in r for i in lot["items"]]
    assert "wi-held" not in lot_items and "wi-free" in lot_items
    assert cli.main([*_root(claimed), "next"]) == 0
    text = capsys.readouterr().out
    assert "claimed by another worker, skipped (brain claims):" in text
    assert "wi-held [todo]" in text and f"claimed by {B}, lot lot-b, until" in text
    assert "1 held by another worker, skipped; 1 stale" in text
    assert "stale claim of" in text and "brain claim --break wi-stale before a lot claims it" in text
    assert "claimed by this session, lot lot-a" in text


def test_an_expired_lease_leaves_the_item_startable_with_the_break_command(lab, brain_home, monkeypatch, capsys):
    repo, other = lab
    _seats(brain_home, monkeypatch)
    claims.take(other, "lab", ["wi-held"], seat=B, session=SID_B, now=NOW - timedelta(hours=6, minutes=1))
    assert cli.main([*_root(repo), "next", "--json"]) == 0
    cur = json.loads(capsys.readouterr().out)["current"]
    assert cur["claimed"] == [] and "wi-held" in [r["id"] for r in cur["startable"]]
    assert "wi-held" in cur["quick_wins"]
    row = next(r for r in cur["startable"] if r["id"] == "wi-held")
    assert row["claim"]["kind"] == "stale"


def test_an_unreachable_remote_shows_the_plan_degraded(claimed, tmp_path, capsys):
    run_git(claimed, "remote", "set-url", "origin", str(tmp_path / "gone.git"))   # the cache's key is the url's
    assert cli.main([*_root(claimed), "next", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["claims"]["state"] == "unreadable" and "fail closed" in out["claims"]["error"]
    assert out["current"]["claimed"] == [] and "wi-held" in [r["id"] for r in out["current"]["startable"]]
    assert cli.main([*_root(claimed), "next"]) == 0
    assert "Claims could not be read" in capsys.readouterr().out
    assert cli.main([*_root(claimed), "wave", "plan", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["claims"]["state"] == "unreadable"
    assert cli.main([*_root(claimed), "wave", "plan"]) == 0
    assert "shown degraded" in capsys.readouterr().out


def test_claims_off_reads_nothing_and_prints_what_it_did(lab, brain_home, monkeypatch, capsys):
    repo, other = lab
    claims.take(other, "lab", ["wi-held"], seat=B, session=SID_B, now=NOW)   # another machine with claims on
    _seats(brain_home, monkeypatch, n=1)   # one seat here: off

    def no_read(*a, **k):
        raise AssertionError("claims read while off")
    monkeypatch.setattr(claims, "listing", no_read)
    monkeypatch.setattr(claims, "planning_store", no_read)
    assert cli.main([*_root(repo), "next"]) == 0
    text = capsys.readouterr().out
    assert "laim" not in text   # no Claims line, no claimed group, no note
    assert cli.main([*_root(repo), "next", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["claims"]["mode"] == "off" and "wi-held" in [r["id"] for r in out["current"]["startable"]]
    assert cli.main([*_root(repo), "wave", "plan"]) == 0
    assert "laim" not in capsys.readouterr().out
    assert cli.main([*_root(repo), "brief", "wi-held", "--coordinator", "local_x"]) == 0
    assert "**Claim:**" not in capsys.readouterr().out


# --- brain wave plan ---

def test_brain_wave_plan_keeps_the_held_item_out_of_the_lots(claimed, capsys):
    wp = lots.plan(claimed / "notes" / "graph", claimed, "", "lab",
                   claims=planclaims.read(claimed, claimed / "notes" / "graph", "lab"))
    assert "wi-held" not in wp.units and {"wi-free", "wi-stale", "wi-mine", "wi-after"} <= set(wp.units)
    assert wp.units["wi-after"].claimed == ["wi-held"] and wp.units["wi-after"].outside == []   # held elsewhere
    assert cli.main([*_root(claimed), "wave", "plan"]) == 0
    text = capsys.readouterr().out
    assert "Claims (read" in text and f"wi-held: claimed by {B}, lot lot-b" in text
    assert "wi-after [P3, waits on wi-held, claimed by another worker]" in text
    assert cli.main([*_root(claimed), "wave", "plan", "--json"]) == 0
    assert set(json.loads(capsys.readouterr().out)["claims"]["held"]) == {"wi-held"}


def test_as_done_keeps_the_claims_read():
    pl = waves.build({"wi-x": {"id": "wi-x", "type": "WorkItem", "status": "todo"}}, [])
    pl.claims = {"wi-x": {"kind": "held"}}
    assert lots.as_done(pl, ["wi-y"]).claims == pl.claims


# --- brain brief ---

def test_brain_brief_refuses_an_item_another_worker_holds(claimed, capsys):
    assert cli.main([*_root(claimed), "brief", "wi-held", "--coordinator", "local_x"]) == 1
    err = capsys.readouterr().err
    assert f"wi-held is claimed by {B}, lot lot-b, until" in err and "another worker holds it" in err


def test_brain_brief_says_the_claim_or_the_line_that_takes_it(claimed, capsys):
    assert cli.main([*_root(claimed), "brief", "wi-free", "--coordinator", "local_x"]) == 0
    text = capsys.readouterr().out
    assert "- **Claim:** none on it (claims on, read" in text and "`brain claim wi-free --lot <lot>`" in text
    assert cli.main([*_root(claimed), "brief", "wi-mine", "--coordinator", "local_x"]) == 0
    assert "- **Claim:** claimed by this session, lot lot-a" in capsys.readouterr().out
    assert cli.main([*_root(claimed), "brief", "wi-stale", "--coordinator", "local_x", "--json"]) == 0
    b = json.loads(capsys.readouterr().out)
    assert b["claim"]["mark"]["kind"] == "stale" and any("brain claim --break wi-stale" in w for w in b["warnings"])


def test_brain_brief_fails_closed_on_an_unreachable_remote(claimed, tmp_path, capsys):
    run_git(claimed, "remote", "set-url", "origin", str(tmp_path / "gone.git"))
    assert cli.main([*_root(claimed), "brief", "wi-free", "--coordinator", "local_x"]) == 2
    err = capsys.readouterr().err
    assert "claims are on and could not be read" in err and "fail closed" in err


def test_brief_claim_of_off_and_degraded_views():
    assert brief.claim_of(planclaims.View(), "wi-x") == ({}, [])
    with pytest.raises(brief.BriefError) as exc:
        brief.claim_of(planclaims.View(mode="on", error="boom"), "wi-x")
    assert exc.value.code == 2
