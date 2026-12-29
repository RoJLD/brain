"""wi-brain-seat-identity (spec-brain-multi-seat § 3.1, OW-2): the seat {machine, harness, account}, declared in
machine.json's additive seats list, picked by BRAIN_SEAT, shown and set by brain seat (a plan, then the owner's
apply), stamped on session records (account and seat) and quota readings (account); an old row reads as the
machine's default seat."""

import io
import json

import pytest
from brain import capture, cli, machine, provenance, quota, schema, seat, usage

ADDRESS = "ada" + "@" + "example.org"   # an e-mail-shaped value (never a real one)
UUID = "0f1e2d3c-4b5a-6978-8a9b-0c1d2e3f4a5b"
RAW = "4c4c4544-0000-1111-2222-b3c04f4e3233"   # an invented install id


@pytest.fixture
def box(monkeypatch, brain_home):
    """A Windows machine named box1 (an invented install id), its BRAIN_HOME the test's."""
    monkeypatch.setenv("BRAIN_MACHINE", "Box1")
    monkeypatch.setattr(machine, "_os", lambda: "windows")
    monkeypatch.setattr(machine, "_install_id_raw", lambda system: RAW)
    brain_home.mkdir(parents=True, exist_ok=True)
    return brain_home


def _seats(home, *entries, **more):
    f = home / "machine.json"
    data = {"v": 1, "name": "box1", "anchor": "a" * 64, "local_id": "l" * 32, "since": "2026-12-01T00:00:00Z",
            **more, "seats": list(entries)}
    f.write_text(json.dumps(data), encoding="utf-8")
    return f


# --- declared, default, picked ---

def test_the_seats_declared_keep_aliases_only_and_mark_one_default(box):
    _seats(box, {"account": "main", "provider": "anthropic", "plan": "Max"}, {"account": ADDRESS},
           {"account": UUID}, {"account": "main", "harness": "Bad Name!"}, {"account": "ide", "harness": "cursor"},
           {"account": "main"}, "not an entry")
    got = seat.declared()
    assert [str(s) for s in got] == ["box1/claude-code/main", "box1/cursor/ide"]
    assert seat.default(got) is None   # two seats, none marked: no default
    _seats(box, {"account": "main"})
    assert str(seat.default()) == "box1/claude-code/main"   # the only seat is the default
    _seats(box, {"account": "main"}, {"account": "b", "default": True}, {"account": "c", "default": True})
    assert str(seat.default()) == "box1/claude-code/b"   # the first marked


def test_the_string_form_never_holds_an_address(box):
    assert seat.text("Box1", "claude-code", "main") == "box1/claude-code/main"
    for bad in (ADDRESS, UUID, "a/b", ""):
        assert seat.text("box1", "claude-code", bad) == ""
    assert seat.SEAT_RE.fullmatch("box1/claude-code/main")
    for bad in (f"box1/claude-code/{ADDRESS}", f"box1/claude-code/{UUID}", "box1/claude-code", "a/b/c/d",
                "box1/claude-code/main\n"):
        assert not seat.SEAT_RE.fullmatch(bad), bad


def test_brain_seat_picks_a_seat_of_this_machine_and_never_falls_back_to_another(box):
    _seats(box, {"account": "a", "default": True}, {"account": "b"}, {"account": "b", "harness": "cursor"})
    seats = seat.declared()
    assert seat.current({}, seats=seats) == (seats[0], "default")
    assert str(seat.current({"BRAIN_SEAT": "b"}, seats=seats)[0]) == "box1/claude-code/b"
    assert str(seat.current({"BRAIN_SEAT": "b"}, "cursor", seats)[0]) == "box1/cursor/b"
    assert str(seat.current({"BRAIN_SEAT": "cursor/b"}, seats=seats)[0]) == "box1/cursor/b"
    assert str(seat.current({"BRAIN_SEAT": "Box1/claude-code/b"}, seats=seats)[0]) == "box1/claude-code/b"
    for bad, why in (("zz", "no such seat"), ("other/claude-code/a", "a seat of other"), ("a/b/c/d", "no such")):
        got, said = seat.current({"BRAIN_SEAT": bad}, seats=seats)
        assert got is None and why in said, bad
    assert seat.current(None, seats=seats)[0] == seats[0]   # no environment read: the default
    assert seat.current({}, seats=[])[0] is None


# --- brain seat set: a plan, then an apply ---

def test_set_plans_then_applies_and_keeps_the_identity(box):
    f = _seats(box)
    change = seat.plan("main", provider="anthropic", plan_label="Max")
    assert change.before == [] and change.after == [
        {"account": "main", "harness": "claude-code", "provider": "anthropic", "plan": "Max", "default": True}]
    assert json.loads(f.read_text(encoding="utf-8"))["seats"] == []   # the plan writes nothing
    seat.apply(change)
    seat.apply(seat.plan("b"))
    data = json.loads(f.read_text(encoding="utf-8"))
    assert (data["name"], data["local_id"]) == ("box1", "l" * 32)   # every other key kept
    assert [s.default for s in seat.declared()] == [True, False]
    seat.apply(seat.plan("b", make_default=True))
    assert [str(s) for s in seat.declared() if s.default] == ["box1/claude-code/b"]
    assert seat.declared()[0].provider == "anthropic"   # an update keeps what it does not name
    seat.apply(seat.plan("main", remove=True))
    assert [str(s) for s in seat.declared()] == ["box1/claude-code/b"]
    with pytest.raises(seat.SeatError, match="no such seat"):
        seat.plan("main", remove=True)


def test_set_refuses_an_address_and_a_stale_plan(box):
    _seats(box)
    for bad in (ADDRESS, UUID, "a b"):
        with pytest.raises(seat.SeatError) as exc:
            seat.plan(bad)
        assert ADDRESS not in str(exc.value).replace(repr(ADDRESS), "")   # said once, quoted, never stored
    with pytest.raises(seat.SeatError, match="harness"):
        seat.plan("main", harness="Not A Name")
    stale = seat.plan("main")
    seat.apply(seat.plan("other"))
    with pytest.raises(seat.SeatError, match="changed since the plan"):
        seat.apply(stale)


def test_apply_keeps_unread_entries_and_says_a_default_removed(box):
    f = _seats(box, {"account": "a", "default": True}, {"account": "b"}, {"account": "c"}, {"account": "x y"})
    change = seat.plan("a", remove=True)
    assert "no other is: mark one with --default" in change.what
    seat.apply(change)
    assert json.loads(f.read_text(encoding="utf-8"))["seats"][-1] == {"account": "x y"}   # the owner's, kept
    assert seat.default() is None and "mark one" not in seat.plan("b", remove=True).what


def test_apply_under_an_identity_doubt_writes_nothing(box, monkeypatch):
    monkeypatch.setattr(machine, "identity", lambda cfg=None, write=True: {})   # a doubt: no first sight written
    with pytest.raises(seat.SeatError, match="no first sight"):
        seat.apply(seat.plan("main"))
    assert not (box / "machine.json").exists()


def test_apply_without_machine_json_writes_its_first_sight(box):
    seat.apply(seat.plan("main"))
    data = json.loads((box / "machine.json").read_text(encoding="utf-8"))
    assert data["name"] == "box1" and data["local_id"] and data["seats"][0]["account"] == "main"
    assert machine.identity({})["state"] == "ok"


def test_cli_shows_and_the_apply_is_the_owners(box, capsys, monkeypatch):
    f = _seats(box, {"account": "main"})
    assert cli.main(["seat"]) == 0
    out = capsys.readouterr().out
    assert "seat     box1/claude-code/main (default)" in out and "session  box1/claude-code/main (default)" in out
    monkeypatch.setenv("BRAIN_SEAT", "nope")
    assert cli.main(["seat", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["seats"][0]["seat"] == "box1/claude-code/main" and got["session"]["seat"] is None
    monkeypatch.delenv("BRAIN_SEAT")
    assert cli.main(["seat", "set", "b", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["applied"] is False
    monkeypatch.setenv("CLAUDECODE", "1")   # an agent's shell: the owner's gesture is refused
    before = f.read_text(encoding="utf-8")
    assert cli.main(["seat", "set", "b", "--apply"]) == 1
    err = capsys.readouterr().err
    assert "brain seat set b --apply" in err and f.read_text(encoding="utf-8") == before
    assert cli.main(["seat", "set", ADDRESS]) == 1
    monkeypatch.delenv("CLAUDECODE")
    assert cli.main(["seat", "set", "b", "--apply"]) == 0
    assert len(seat.declared()) == 2


# --- stamped on session records and quota readings ---

def test_a_session_takes_its_seat_and_brain_account_still_wins(box):
    _seats(box, {"account": "a", "provider": "bedrock", "plan": "Team", "default": True}, {"account": "b"})
    got = provenance.resolve("claude-opus-5-5", "2026-12-07")   # no environment (record sr, backfill): the default
    assert (got["account"], got["seat"], got["provider"], got["plan"]) == ("a", "box1/claude-code/a", "bedrock",
                                                                          "Team")
    got = provenance.resolve("claude-opus-5-5", "2026-12-07", env={"BRAIN_SEAT": "b"})
    assert (got["account"], got["seat"], got["provider"]) == ("b", "box1/claude-code/b", "anthropic")
    got = provenance.resolve("claude-opus-5-5", "2026-12-07", env={"BRAIN_SEAT": "b", "BRAIN_ACCOUNT": "c"})
    assert (got["account"], got["seat"]) == ("c", "box1/claude-code/c")
    accounts = {"accounts": [{"alias": "cfg", "plan": "Pro"}]}   # config.json's account: after the machine's seat
    assert provenance.resolve("claude-opus-5-5", "2026-12-07", accounts)["account"] == "a"
    _seats(box)
    got = provenance.resolve("claude-opus-5-5", "2026-12-07", accounts)
    assert (got["account"], got["seat"]) == ("cfg", "box1/claude-code/cfg")
    assert "seat" not in provenance.resolve("claude-opus-5-5", "2026-12-07")   # no account: no seat


def test_an_old_row_reads_as_the_machines_default_seat_and_its_own_seat_wins(box):
    old = {"v": 1, "id": "sr-2026-11-01-aaaabbbb", "tool": "claude-code", "session_id": "aaaabbbb-1111",
           "status": "closed", "model": "claude-opus-5-5", "start": "2026-11-01T10:00:00Z"}
    _seats(box, {"account": "a"})
    assert provenance.of_row(old)["seat"] == "box1/claude-code/a"
    assert seat.of_row(old) == "box1/claude-code/a"
    other = {**old, "account": "z", "seat": "pc2/claude-code/z"}
    assert provenance.of_row(other)["seat"] == "pc2/claude-code/z" == seat.of_row(other)
    annotated = provenance.of_row(other)
    assert provenance.of_row({**other, **annotated}) == annotated   # idempotent
    masked = provenance.of_row({**old, "account": ADDRESS, "seat": f"pc2/claude-code/{ADDRESS}"})
    assert (masked["account"], masked["seat"]) == ("(masked)", "(none)")


def test_the_record_validates_its_seat(box):
    sr = {"v": 1, "id": "sr-2026-11-01-aaaabbbb", "tool": "claude-code", "session_id": "aaaabbbb-1111",
          "status": "closed", "start": "2026-11-01T10:00:00Z", "end": "2026-11-01T11:00:00Z", "account": "a",
          "seat": "box1/claude-code/a"}
    assert schema.check("sr", sr)[0] == []
    assert any(e.startswith("sr.seat") for e in schema.check("sr", {**sr, "seat": "box1/claude-code/b"})[0])
    for bad in (f"box1/claude-code/{ADDRESS}", f"box1/claude-code/{UUID}", "box1/claude-code", "a/b/c/d"):
        errors = schema.check("sr", {**sr, "seat": bad})[0]
        assert any(e.startswith("sr.seat") for e in errors) and ADDRESS not in " ".join(errors), bad


def test_the_stop_hook_stamps_the_seat_brain_seat_picks(fixture_transcript, box, monkeypatch, tmp_path):
    _seats(box, {"account": "a", "default": True}, {"account": "b"})
    t = tmp_path / "s.jsonl"
    t.write_bytes(fixture_transcript.read_bytes())
    payload = {"session_id": "aaaabbbb-1111-2222-3333-444455556666", "transcript_path": str(t)}
    monkeypatch.setenv("BRAIN_SEAT", "b")
    assert capture.main(["stop"], stdin=io.StringIO(json.dumps(payload))) == 0
    sr = json.loads((box / "sessions" / f"{payload['session_id']}.json").read_text(encoding="utf-8"))
    assert (sr["account"], sr["seat"]) == ("b", "box1/claude-code/b") and schema.check("sr", sr)[0] == []
    assert provenance.captured(payload["session_id"])["seat"] == "box1/claude-code/b"
    monkeypatch.setenv("BRAIN_SEAT", ADDRESS)   # picks none: said without its value, no seat taken in its stead
    assert capture.main(["stop"], stdin=io.StringIO(json.dumps(payload))) == 0
    text = (box / "sessions" / f"{payload['session_id']}.json").read_text(encoding="utf-8")
    assert ADDRESS not in text and "seat" not in json.loads(text)
    log = (box / "ledger" / "errors.log").read_text(encoding="utf-8")
    assert "BRAIN_SEAT picks no seat" in log and ADDRESS not in log


def test_a_quota_reading_carries_its_account(box, monkeypatch):
    from datetime import datetime, timezone

    now = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(usage, "now_utc", lambda: now)
    resets = quota.parse_time("2026-12-14T12:00Z", now)
    assert "account" not in quota.observe(10, resets=resets)   # no seat, no account: nothing stamped
    _seats(box, {"account": "a", "default": True}, {"account": "b"})
    assert quota.observe(11, resets=resets)["account"] == "a"
    monkeypatch.setenv("BRAIN_SEAT", "b")
    assert quota.observe(12, resets=resets)["account"] == "b"
    assert [r.get("account") for r in quota.load_readings()] == [None, "a", "b"]   # old rows read as before


@pytest.mark.parametrize("typed", ["12345678-1234-4234-8234-123456789abc", "ada@example.org"])
@pytest.mark.parametrize("option", ["account", "--harness", "--provider", "--plan"])
def test_an_id_typed_by_mistake_is_refused_and_never_printed_back(box, capsys, typed, option):
    argv = ["seat", "set", typed] if option == "account" else ["seat", "set", "work", option, typed]
    assert cli.main(argv) == 1
    got = capsys.readouterr()
    assert typed not in got.out + got.err and "what was typed: " in got.err


def test_a_plan_label_that_ends_on_an_id_is_refused_before_it_is_cut(box):
    with pytest.raises(seat.SeatError, match="what was typed: a plan"):
        seat.plan("work", plan_label="the plan of the team 12345678-1234-4234-8234-123456789abc")
    with pytest.raises(seat.SeatError, match="'a b': an alias"):   # a plain mistake is still shown
        seat.plan("a b")
