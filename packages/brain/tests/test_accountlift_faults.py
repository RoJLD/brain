"""The account's lift of the usage guard when something is wrong (brain.accountlift,
wi-brain-usage-allow-across-machines): a line or a key gone, a forged or broken line, clocks apart, two accounts, a git
that never answers, a file that cannot be written; and what the owner is told. Ada's invented machines, as in
test_accountlift."""

import contextlib
import json
import os
import subprocess
import sys
import threading
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest
from brain import accountlift, cli, governor, msg, stream, timing
from brain.commands import usage as usage_cmd
from test_accountlift import NOW, fleet, h, line, m, two  # noqa: F401 - fleet and two are fixtures


@pytest.fixture
def three(fleet):  # noqa: F811
    fleet.key("alpha", "beta", "gamma")
    return fleet


def store_home(fl, name):
    return fl.tmp / f"home-{name}" / "stream" / stream.key_of(str(fl.remote))


def forget_the_fetch(fl, name):
    """The last fetch of ``name`` made old, so that its next look starts one."""
    f = store_home(fl, name) / "state.json"
    f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "fetched": "2026-01-01T00:00:00Z"}),
                 encoding="utf-8")


def seat(fl, name, account):
    """The default seat ``name`` declares: ``account``'s, none with ''."""
    with fl.on(name) as home:
        (home / "machine.json").write_text(json.dumps({"v": 1, "name": name, "seats": [
            {"account": account, "harness": "claude-code", "default": True}] if account else []}), encoding="utf-8")


def raw(fl, name, data: bytes):
    """Bytes put as they are at the end of ``name``'s allow file, and pushed."""
    with fl.on(name):
        st, path = fl.store(), "streams/allow/owner.jsonl"
        old = stream.tip(st)
        new = stream._commit(st, [old] if old else [], {path: stream._read_blob(st, old, path) + data}, "raw")
        assert stream.git(st.repo, "update-ref", st.branch, new).returncode == 0 and stream.push(st).pushed


@contextlib.contextmanager
def unreachable(fl):
    """The remote gone for the block, as with no network."""
    away = fl.remote.with_name("away.git")
    fl.remote.rename(away)
    try:
        yield
    finally:
        away.rename(fl.remote)


def fetch_fails(mp):
    """The command's fetch fails, its push still passes."""
    mp.setattr(stream, "fetch", lambda st, timeout=60: stream.Sync(error="the remote could not be read"))


def slept(monkeypatch, do):
    """``do`` in place of the hook's own sleep: subprocess, which sleeps too, keeps the real one."""
    monkeypatch.setattr(accountlift, "time", SimpleNamespace(time=time.time, monotonic=time.monotonic, sleep=do))


def run(fl, monkeypatch, capsys, name, at, *args):
    """``brain usage ...`` typed on ``name`` at ``at``: what it prints."""
    monkeypatch.setattr(governor, "_now", lambda: at)
    monkeypatch.chdir(fl.root)
    with fl.on(name):
        assert cli.main(["usage", *args]) == 0
    return capsys.readouterr().out


# --- an end stays an end ---

@pytest.mark.parametrize("lost", ["removed machine", "rotated key", "deleted branch"])
def test_an_end_that_was_read_holds_whatever_becomes_of_its_line(three, lost):
    three.allow("alpha", 6, "critical")
    three.allow("beta", 0, at=NOW + h(1))
    three.fetch("alpha", "gamma")
    for name in ("alpha", "gamma"):
        assert three.hook(name, NOW + h(1))[0] == "deny"
    if lost == "removed machine":
        three.keys.pop("beta")
    elif lost == "rotated key":
        with three.on("beta"):
            facts = msg.key_init("beta", rotate=True)
        three.keys["beta"] = {"age": facts["public"], "sign": facts["sign"]}
    else:
        subprocess.run(["git", f"--git-dir={three.remote}", "update-ref", "-d", "refs/heads/machines/beta"], check=True)
    three.save()
    three.fetch("alpha", "gamma")
    for name in ("alpha", "gamma"):
        assert three.hook(name, NOW + h(2))[0] == "deny"
    three.allow("alpha", 1, "critical", at=NOW + h(3))   # a newer word lifts again
    three.fetch("gamma")
    assert three.hook("alpha", NOW + h(3) + m(1)) is None and three.hook("gamma", NOW + h(3) + m(1)) is None


def test_an_end_first_read_behind_a_newer_lift_holds_too(three):
    three.allow("alpha", 6, "critical")
    three.allow("beta", 0, at=NOW + h(1))
    three.allow("beta", 1, "warn", at=NOW + h(2))
    three.fetch("gamma")
    assert three.hook("gamma", NOW + h(2) + m(1))[0] == "deny"
    three.keys.pop("beta")
    three.save()
    assert three.hook("gamma", NOW + h(2) + m(1))[0] == "deny"   # not alpha's first lift again


def test_an_old_line_put_back_in_the_derived_file_lifts_nothing(two):  # noqa: F811
    two.allow("alpha", 6, "critical")
    two.fetch("beta")
    assert two.hook("beta") is None
    f = store_home(two, "beta") / "allow.json"
    before = json.loads(f.read_text(encoding="utf-8"))["line"]
    two.allow("alpha", 0, at=NOW + h(1))
    two.fetch("beta")
    assert two.hook("beta", NOW + h(1) + m(1))[0] == "deny"
    f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "line": before}), encoding="utf-8")
    assert two.hook("beta", NOW + h(1) + m(1))[0] == "deny"


def test_an_end_and_a_lift_of_the_same_time_end_it(three):
    three.write("alpha", line(), "alpha")
    three.write("beta", line("beta", until=NOW, checks=[]), "beta")
    three.fetch("gamma")
    decision, reason = three.hook("gamma", NOW + m(1))
    assert decision == "deny" and "was ended on beta" in reason
    three.keys.pop("beta")   # the end's line gone: its time still counts, a tie included
    three.save()
    assert three.hook("gamma", NOW + m(1))[0] == "deny"


def test_a_lift_that_was_not_sent_is_ended_from_elsewhere_for_good(two):  # noqa: F811
    two.keystores["alpha"].clear()
    two.allow("alpha", 6, "critical")
    two.allow("beta", 0, at=NOW + h(1))
    two.fetch("alpha")
    assert two.hook("alpha", NOW + h(1) + m(1))[0] == "deny"
    two.keys.pop("beta")
    two.save()
    assert two.hook("alpha", NOW + h(2))[0] == "deny"
    rec, _ = two.allow("alpha", 1, "memory", at=NOW + h(2))   # which takes nothing from it, not its end either
    assert rec["checks"] == ["memory"] and rec["until"] == "2026-11-04T12:00:00Z"


@pytest.mark.parametrize("sent", [True, False])
def test_an_allow_never_brings_back_what_was_ended_elsewhere(two, sent):  # noqa: F811
    two.allow("alpha", 6, "critical")
    two.allow("beta", 0, at=NOW + h(1))
    two.fetch("alpha")
    assert two.hook("alpha", NOW + h(1))[0] == "deny"
    if not sent:
        two.keystores["alpha"].clear()
    _, said = two.allow("alpha", 1, "warn", at=NOW + h(2))   # the first lift would still run
    assert said["sent"] is sent and list(said["checks"]) == ["warn"]
    two.fetch("beta")
    for name in ("alpha", "beta"):
        assert two.hook(name, NOW + h(2) + m(1))[0] == "deny"
    assert two.hook("alpha", NOW + h(2) + m(1), pct=85) is None


def test_an_end_found_by_the_commands_own_fetch_is_not_undone_when_nothing_is_sent(two):  # noqa: F811
    two.allow("alpha", 6, "critical")
    two.allow("beta", 0, at=NOW + h(1))
    two.keystores["alpha"].clear()   # alpha has not read the end; its allow of warn fetches it, then cannot sign
    assert not two.allow("alpha", 1, "warn", at=NOW + h(2))[1]["sent"]
    assert two.hook("alpha", NOW + h(2) + m(1))[0] == "deny" and two.hook("alpha", NOW + h(2) + m(1), pct=85) is None


def test_a_lift_typed_here_holds_here_when_the_fetch_brings_an_end_of_a_clock_ahead(two):  # noqa: F811
    two.allow("beta", 0, at=NOW + m(3))   # beta's clock is 3 min ahead; alpha has not read this
    two.keystores["alpha"].clear()
    _, said = two.allow("alpha", 1, "critical", at=NOW)
    assert not said["sent"] and list(said["checks"]) == ["critical", "warn"]
    assert two.hook("alpha", NOW + m(1)) is None


def test_an_allow_of_another_check_brings_back_no_check_that_an_unsent_end_ended(two):  # noqa: F811
    two.allow("alpha", 6, "critical")
    two.fetch("beta")
    with unreachable(two):
        _, said = two.allow("beta", 0, at=NOW + h(1))
    assert not said["sent"] and said["kept"]
    _, said = two.allow("alpha", 1, "warn", at=NOW + h(2))   # alpha has read no end: its line still names critical
    assert said["sent"] and set(said["checks"]) == {"critical", "warn"}
    two.fetch("beta")
    assert two.hook("beta", NOW + h(2) + m(5))[0] == "deny"
    with two.on("beta"):
        assert stream.push(two.store()).pushed
    two.fetch("alpha")
    for name in ("alpha", "beta"):
        assert two.hook(name, NOW + h(5))[0] == "deny"


def test_an_allow_sent_without_reading_an_end_brings_back_no_check_it_ended(three, monkeypatch):
    three.allow("alpha", 6, "critical")
    three.allow("beta", 0, at=NOW + h(1))
    three.fetch("gamma")
    assert three.hook("gamma", NOW + h(1) + m(1))[0] == "deny"
    with monkeypatch.context() as mp:
        fetch_fails(mp)
        _, said = three.allow("alpha", 9, "wave_quota", at=NOW + h(2))
    assert said["sent"] and not said["read"]
    three.fetch("alpha", "beta", "gamma")
    for name in ("alpha", "beta", "gamma"):
        assert three.hook(name, NOW + h(5))[0] == "deny"


@pytest.mark.parametrize("typed_on", ["alpha", "beta"])
def test_an_allow_that_is_not_sent_keeps_here_what_it_says_is_lifted(two, typed_on):  # noqa: F811
    two.allow("alpha", 6, "critical")
    two.fetch("beta")
    two.keystores[typed_on].clear()
    _, said = two.allow(typed_on, 1, "warn", at=NOW + h(1))
    assert not said["sent"] and said["checks"] == {c: "2026-11-04T15:00:00.000Z" for c in ("critical", "warn")}
    two.keys.pop("alpha")   # the line it came from goes: allow.json says it, under its own times
    two.save()
    assert two.hook(typed_on, NOW + h(5)) is None and two.hook(typed_on, NOW + h(6))[0] == "deny"
    two.allow(typed_on, 0, at=NOW + h(5))
    assert two.hook(typed_on, NOW + h(5) + m(1))[0] == "deny"


def test_what_an_allow_that_is_not_sent_keeps_lengthens_none_of_this_machines_checks(two):  # noqa: F811
    two.allow("alpha", 6, "critical")
    two.fetch("beta")
    rec, _ = two.allow("beta", 1, "memory", at=NOW + m(30))
    assert rec["account"] == {}   # an allow of its own checks takes nothing from alpha's line
    two.keystores["beta"].clear()
    rec, _ = two.allow("beta", 1, "warn", "memory", at=NOW + h(1))
    assert rec["until"] == "2026-11-04T11:00:00Z" and "critical" in rec["checks"]
    two.keys.pop("alpha")
    two.save()
    assert two.hook("beta", NOW + h(1) + m(59)) is None and two.hook("beta", NOW + h(2))[0] == "deny"


def test_an_allow_that_is_not_sent_keeps_no_lift_from_ending_elsewhere(two):  # noqa: F811
    two.allow("alpha", 6, "critical")
    two.fetch("beta")
    two.keystores["beta"].clear()
    two.allow("beta", 1, "wave_quota", at=NOW + h(1))
    assert two.hook("beta", NOW + h(1) + m(1)) is None
    lift = [r for r in two.ledger("beta") if r["check"] == "critical"][-1]["lift"]
    assert lift["from"] == "alpha"   # still said as alpha's
    two.allow("alpha", 0, at=NOW + h(2))
    two.fetch("beta")
    assert two.hook("beta", NOW + h(2) + m(1))[0] == "deny"


def test_an_allow_typed_after_an_end_holds_beside_a_longer_one_typed_before(two):  # noqa: F811
    """critical lifts warn too: what the owner allows since the end is not lost with what the end ended."""
    two.allow("alpha", 6, "critical")
    with unreachable(two):
        two.allow("beta", 0, at=NOW + h(1))
    _, said = two.allow("alpha", 1, "warn", at=NOW + h(2))
    assert said["checks"] == {c: "2026-11-04T15:00:00.000Z" for c in ("critical", "warn")}   # no shorter there
    assert [r["at"] for r in two.lines("alpha")[-1]["checks"]["warn"]] == [
        "2026-11-04T11:00:00.000Z", "2026-11-04T09:00:00.000Z"]
    two.fetch("beta")
    assert two.hook("beta", NOW + h(2) + m(5), pct=85) is None and two.hook("beta", NOW + h(3), pct=85)[0] == "ask"
    row = [r for r in two.ledger("beta") if r["check"] == "allow" and r["decision"] == "allowed"][-1]
    assert (row["checks"], row["until"]) == (["warn"], "2026-11-04T12:00:00.000Z")   # what it lifts here
    with two.on("beta"):
        assert stream.push(two.store()).pushed
    two.fetch("alpha")
    assert two.hook("alpha", NOW + h(2) + m(6), pct=85) is None and two.hook("alpha", NOW + h(2) + m(6))[0] == "deny"
    two.keys.pop("alpha")   # its line gone: allow.json says the same allows
    two.save()
    assert two.hook("alpha", NOW + h(2) + m(6), pct=85) is None and two.hook("alpha", NOW + h(2) + m(6))[0] == "deny"
    assert two.hook("alpha", NOW + h(3), pct=85)[0] == "ask"


@pytest.mark.parametrize("sent", [True, False])
def test_a_shorter_allow_never_shortens_a_longer_one_of_the_same_check(two, sent):  # noqa: F811
    if not sent:
        two.keystores["alpha"].clear()
    two.allow("alpha", 6, "critical")
    _, said = two.allow("alpha", 1, "critical", at=NOW + h(1))
    assert said["sent"] is sent and said["checks"]["critical"] == "2026-11-04T15:00:00.000Z"
    two.fetch("beta")
    for name in ("alpha", "beta") if sent else ("alpha",):
        assert two.hook(name, NOW + h(5)) is None and two.hook(name, NOW + h(6))[0] == "deny"


def test_the_newest_end_is_the_one_kept_when_a_newer_lift_hides_two(three):
    ends = [line("beta", at=NOW + at, until=NOW, checks=[]) for at in (-h(1), h(1))]
    for rec in ends:
        three.write("beta", rec, "beta")
    lift = line(at=NOW + h(2), until=NOW + h(3), checks=["warn"])
    lift["checks"]["critical"] = line(until=NOW + h(9))["checks"]["critical"]   # allowed between the two ends
    three.write("alpha", lift, "alpha")
    three.fetch("gamma")
    assert three.hook("gamma", NOW + h(2) + m(1))[0] == "deny"
    assert three.hook("gamma", NOW + h(2) + m(1), pct=85) is None


# --- lines that count for nothing, whatever they hold ---

def _forged(n, signature=None, who="beta"):
    recs = (line(who, at=NOW + h(1) + timedelta(seconds=i + 1), until=NOW + h(9)) for i in range(n))
    return b"".join(json.dumps({**r, **({"sig": signature} if signature else {})}).encode() + b"\n" for r in recs)


@pytest.mark.parametrize("where", ["stranger", "beta"])
@pytest.mark.parametrize("bad", [
    lambda who: json.dumps({**line(who), "at": "0001-01-01T00:00:00+23:00"}).encode(),
    lambda who: json.dumps({**line(who), "at": "9999-12-31T23:59:59-23:00"}).encode(),
    lambda who: json.dumps({**line(who), "at": "9999-12-31T12:00:00Z",
                            "checks": {"critical": [{"at": "9999-12-31T12:00:00Z",
                                                     "until": "9999-12-31T23:00:00Z"}]}}).encode(),
    lambda who: b"[" * 200_000,
    lambda who: b'{"v":1,"kind":"allow","machine":"' + who.encode() + b'","sig":' + b"[" * 900 + b"]" * 900 + b"}",
    lambda who: b'{"v":1,"id":' + b"[" * 900 + b"]" * 900 + b"}",
], ids=["year 1", "year 9999", "the last day", "an endless nesting", "a deep signature", "a deep id"])
def test_a_broken_line_hides_no_end_and_stops_no_lift(two, bad, where):  # noqa: F811
    two.allow("alpha", 6, "critical")
    two.allow("beta", 0, at=NOW + h(1))
    raw(two, where, bad(where) + b"\n")
    two.fetch("alpha")
    assert two.hook("alpha", NOW + h(1) + m(1))[0] == "deny"
    _, said = two.allow("beta", 2, "critical", at=NOW + h(2))
    assert said["sent"], said["why"]
    two.fetch("alpha")
    assert two.hook("alpha", NOW + h(2) + m(1)) is None


def test_unsigned_lines_hide_no_end(three):
    three.allow("alpha", 6, "critical")
    three.allow("beta", 0, at=NOW + h(1))
    raw(three, "beta", _forged(accountlift.TRIES + 5))
    three.fetch("alpha", "gamma")
    for name in ("alpha", "gamma"):
        assert three.hook(name, NOW + h(2))[0] == "deny"


@pytest.mark.parametrize("n, decided", [(accountlift.TRIES - 1, True), (accountlift.TRIES + 5, False)])
def test_past_the_signatures_tried_an_older_lift_is_not_believed(three, n, decided):
    """Each try costs a signature's check, so they are bounded; past the bound what the machine said is unknown."""
    three.write("beta", line("beta", at=NOW - h(1), until=NOW + h(3), checks=["warn"]), "beta")
    with three.on("beta"):
        signature = msg.sign(line("beta"), "beta", accountlift.NAMESPACE)
    three.allow("alpha", 6, "critical")
    raw(three, "beta", _forged(n, signature))   # beta's own signature, of another line
    three.fetch("gamma")
    assert (three.hook("gamma", NOW + h(2)) is None) is decided


def test_an_end_older_than_what_could_not_be_judged_is_believed(three):
    """An own lift, then an end on beta, then lines on gamma's branch that do not verify, past the bound."""
    three.keystores["alpha"].clear()
    three.allow("alpha", 6, "critical")   # not sent: alpha's allow.json alone says it
    three.allow("beta", 0, at=NOW + h(1))
    with three.on("gamma"):
        signature = msg.sign(line("gamma"), "gamma", accountlift.NAMESPACE)
    raw(three, "gamma", _forged(accountlift.TRIES + 2, signature, "gamma"))
    three.fetch("alpha")
    assert three.hook("alpha", NOW + h(2))[0] == "deny"


@pytest.mark.parametrize("moved", ["the keys", "the account"])
def test_the_derived_file_is_built_again_when_what_judges_a_line_moves(two, moved):  # noqa: F811
    """With no fetch since: a line that counted for nothing counts at once."""
    seat(two, "alpha", "main")
    two.allow("alpha", 2, "critical")
    two.fetch("beta")
    declared = two.keys["alpha"]
    if moved == "the keys":
        two.keys.pop("alpha")
        two.save()
    else:
        seat(two, "beta", "work")
    assert two.hook("beta")[0] == "deny"
    if moved == "the keys":
        two.keys["alpha"] = declared
        two.save()
    else:
        seat(two, "beta", "main")
    assert two.hook("beta") is None


# --- clocks apart ---

def test_an_end_typed_on_a_machine_whose_clock_is_behind_ends_it_everywhere(two):  # noqa: F811
    two.allow("alpha", 6, "critical", at=NOW + m(10))   # alpha's clock is 10 min ahead of beta's
    two.fetch("beta")
    _, said = two.allow("beta", 0, at=NOW)
    assert said["sent"] and "alpha's clock" in accountlift.told(said, 0)
    two.fetch("alpha")
    assert two.hook("alpha", NOW + m(11))[0] == "deny"
    for later in (m(1), m(12), h(2)):
        assert two.hook("beta", NOW + later)[0] == "deny"


def test_one_end_ends_every_lift_of_a_clock_ahead(three):
    three.allow("alpha", 2, "critical", at=NOW + h(1))   # alpha's clock is an hour ahead: typed at 9:00, then 9:45
    three.allow("alpha", 1, "critical", at=NOW + h(1) + m(45))
    _, said = three.allow("beta", 0, at=NOW + m(46))
    assert said["sent"] and [r["at"] for r in three.lines("beta") if r["machine"] == "beta"] == [
        "2026-11-04T09:46:00.000Z", "2026-11-04T10:00:00.000Z", "2026-11-04T10:45:00.000Z"]
    three.fetch("gamma")
    for later in (m(47), m(56), m(70), m(99), m(101), h(2)):   # each lift would count from its own hour, less 5 min
        for name in ("beta", "gamma"):
            three.fetch(name)
            assert three.hook(name, NOW + later)[0] == "deny", (name, later)
    three.allow("beta", 0, at=NOW + m(48))
    assert len([r for r in three.lines("beta") if r["machine"] == "beta"]) == 4   # these have their end already


def test_the_lifts_dated_ahead_that_one_end_ends_are_bounded(two, monkeypatch):  # noqa: F811
    monkeypatch.setattr(accountlift, "AHEAD", 2)
    for i in range(3):
        two.allow("alpha", 2, "critical", at=NOW + h(1) + m(i))
    two.allow("beta", 0, at=NOW)
    assert [r["at"][11:16] for r in two.lines("beta") if r["machine"] == "beta"] == ["09:00", "10:01", "10:02"]


def test_an_end_typed_again_reaches_the_older_lifts_dated_ahead(two, monkeypatch):  # noqa: F811
    monkeypatch.setattr(accountlift, "AHEAD", 2)
    for i in range(6):
        two.allow("alpha", 2, "critical", at=NOW + h(1) + m(i))
    for i in range(4):
        two.allow("beta", 0, at=NOW + timedelta(seconds=i))
    sent = [r["at"][11:16] for r in two.lines("beta") if r["machine"] == "beta"]
    assert sent == ["09:00", "10:04", "10:05", "09:00", "10:02", "10:03", "09:00", "10:00", "10:01", "09:00"]


def test_a_line_dated_far_ahead_keeps_no_lift_from_ending(two):  # noqa: F811
    two.allow("alpha", 6, "critical", at=NOW + timedelta(days=30))   # its clock was wrong, then right again
    two.allow("alpha", 6, "critical", at=NOW)
    two.fetch("beta")
    assert two.hook("beta", NOW + m(1)) is None
    two.allow("beta", 0, at=NOW + h(1))
    two.fetch("alpha")
    for name in ("alpha", "beta"):
        assert two.hook(name, NOW + h(1) + m(1))[0] == "deny"


def test_an_end_typed_under_a_wrong_clock_leaves_no_machine_deaf(two):  # noqa: F811
    two.allow("beta", 0, at=NOW + timedelta(days=30))
    two.allow("alpha", 2, "critical", at=NOW)
    two.fetch("beta")
    assert two.hook("beta", NOW + m(1)) is None
    two.allow("beta", 0, at=NOW + m(2))   # and the right clock ends it
    two.fetch("alpha")
    for name in ("alpha", "beta"):
        assert two.hook(name, NOW + m(3))[0] == "deny"


def test_an_end_dated_ahead_counts_from_its_hour_and_is_kept(two):  # noqa: F811
    two.allow("alpha", 6, "critical")
    two.allow("beta", 0, at=NOW + m(10))   # beta's clock is ahead: alpha reads it as dated ahead
    two.fetch("alpha")
    assert two.hook("alpha", NOW + m(1)) is None and two.hook("alpha", NOW + m(6))[0] == "deny"
    two.keys.pop("beta")
    two.save()
    assert two.hook("alpha", NOW + m(20))[0] == "deny"


def test_an_end_read_while_dated_ahead_holds_at_its_hour_whatever_becomes_of_its_line(three):
    three.allow("beta", 6, "critical")
    three.allow("alpha", 0, at=NOW + m(40))   # typed at 9:10: alpha's clock is 30 min ahead
    three.fetch("beta", "gamma")
    for name in ("beta", "gamma"):
        assert three.hook(name, NOW + m(11)) is None
    three.keys.pop("alpha")
    three.save()
    three.fetch("beta", "gamma")
    for name in ("beta", "gamma"):
        assert three.hook(name, NOW + m(34)) is None   # it waits for its hour, less 5 min
        assert three.hook(name, NOW + m(35))[0] == "deny" and three.hook(name, NOW + h(4))[0] == "deny"


def test_an_end_dated_ahead_counts_at_its_hour_behind_a_newer_line_dated_ahead(three):
    three.allow("beta", 6, "critical")
    three.allow("alpha", 0, at=NOW + h(1) + m(5))   # alpha's clock is an hour ahead: typed at 9:05, then 9:50
    three.allow("alpha", 1, "warn", at=NOW + h(1) + m(50))
    three.fetch("gamma")
    assert three.hook("gamma", NOW + m(51)) is None   # then no network: what it read decides
    assert three.hook("gamma", NOW + m(59)) is None and three.hook("gamma", NOW + h(1))[0] == "deny"


def test_the_ends_dated_ahead_that_are_kept_are_bounded_and_noted_at_once(two, monkeypatch):  # noqa: F811
    monkeypatch.setattr(accountlift, "AHEAD", 2)
    for i in range(4):
        two.write("alpha", line(at=NOW + h(1) + m(i), until=NOW, checks=[]), "alpha")
    two.fetch("beta")
    writes, real = [], timing.append_text
    monkeypatch.setattr(timing, "append_text", lambda f, text, **k: (
        writes.append(text) if f.name == "allow-ended.jsonl" else None, real(f, text, **k)))
    assert two.hook("beta", NOW + m(1))[0] == "deny" and two.hook("beta", NOW + m(2))[0] == "deny"
    assert len(writes) == 1   # one wait for the file's lock, however many ends
    assert sorted(json.loads(ln)["at"][11:16] for ln in writes[0].splitlines()) == ["10:02", "10:03"]


@pytest.mark.parametrize("ended_on", ["alpha", "beta"])
def test_an_allow_says_that_an_end_dated_ahead_will_stop_it(three, ended_on):
    three.allow("alpha", 2, "critical", at=NOW + m(30))   # alpha's clock is 30 min ahead
    end = NOW + m(35) if ended_on == "alpha" else NOW + m(5)   # typed at 9:05
    three.allow(ended_on, 0, at=end)
    first = NOW + m(35) if ended_on == "alpha" else NOW + m(30)
    _, said = three.allow("beta", 2, "critical", at=NOW + m(10))
    told = accountlift.told(said, 2)
    assert said["sent"] and told.startswith("account: critical, warn lifted until 2026-11-04 11:10 UTC; sent, ")
    minutes = int((first - NOW - m(10)).total_seconds() // 60)
    assert told.endswith(f"; it holds until {accountlift._utc(first - m(5))} at most: an end is dated "
                         f"{accountlift._utc(first)}, {minutes} min ahead of this machine's clock, by alpha's: check "
                         "both, and type it again then")
    three.fetch("gamma")
    for name in ("beta", "gamma"):
        assert three.hook(name, first - m(6)) is None and three.hook(name, first - m(5))[0] == "deny"
    _, said = three.allow("beta", 2, "critical", at=first - m(4))   # as it says
    assert "at most" not in accountlift.told(said, 2)
    three.fetch("gamma")
    for name in ("beta", "gamma"):
        assert three.hook(name, NOW + h(2)) is None


def test_an_allow_that_ends_before_an_end_dated_ahead_says_nothing_of_it(two):  # noqa: F811
    two.allow("alpha", 0, at=NOW + h(3))
    assert "at most" not in accountlift.told(two.allow("beta", 1, "critical")[1], 1)
    two.keystores["beta"].clear()
    _, said = two.allow("beta", 6, "critical", at=NOW + m(1))   # not sent: it stops here all the same
    told = accountlift.told(said, 6)
    assert not said["sent"] and "it holds until 2026-11-04 11:55 UTC at most" in told and "by alpha's" in told
    two.keys.pop("alpha")   # whose clock it was is no longer known
    two.save()
    told = accountlift.told(two.allow("beta", 6, "critical", at=NOW + m(2))[1], 6)
    assert "178 min ahead of this machine's clock: check the clocks" in told


def test_an_allow_names_the_first_end_dated_ahead_that_stops_it(two):  # noqa: F811
    for ahead in (m(90), m(65)):
        two.write("alpha", line(at=NOW + ahead, until=NOW, checks=[]), "alpha")
    assert "stops" not in two.allow("beta", 1, "critical")[1]   # over at 10:00, when the end of 10:05 starts to count
    stops = two.allow("beta", 1, "critical", at=NOW + m(1))[1]["stops"]
    assert stops == {"at": "2026-11-04T10:05:00.000Z", "until": "2026-11-04T10:00:00.000Z", "minutes": 64,
                     "machine": "alpha"}


def test_an_end_dated_ahead_by_this_machines_own_clock_names_no_other_machine(two):  # noqa: F811
    two.allow("beta", 0, at=NOW + h(1))   # then its clock is put right
    _, said = two.allow("beta", 2, "critical")
    assert "60 min ahead of this machine's clock: check the clocks" in accountlift.told(said, 2)


def test_an_end_is_noted_once_however_often_the_lines_are_read_again(two):  # noqa: F811
    for at in (m(1), m(3), h(2), h(3)):
        two.write("alpha", line(at=NOW + at, until=NOW, checks=[]), "alpha")
    for i in range(3):
        two.allow("alpha", 1, "warn", at=NOW + m(4 + i))   # the branch moves: the derived file is built again
        two.fetch("beta")
        two.hook("beta", NOW + m(5 + i))
        noted = (two.tmp / "home-beta" / "usage" / "allow-ended.jsonl").read_text(encoding="utf-8").splitlines()
        assert sorted(json.loads(ln)["at"][11:16] for ln in noted) == ["09:01", "09:03", "11:00", "12:00"]


@pytest.mark.parametrize("apart", [False, True])
def test_a_lift_that_was_ended_stays_ended_when_its_machines_clock_is_put_right(three, apart):
    three.allow("beta", 6, "critical", at=NOW + m(44))   # beta's clock is 44 min ahead
    if apart:   # the end of 9:44 is read first, the one of 9:05 with a later fetch
        three.write("gamma", line("gamma", at=NOW + m(44), until=NOW, checks=[]), "gamma")
        three.fetch("beta")
        assert three.hook("beta", NOW + m(48))[0] == "deny"
    three.allow("alpha", 0, at=NOW + m(5))   # dated 9:05, and 9:44 for the lift dated ahead
    three.fetch("beta")
    assert three.hook("beta", NOW + m(50))[0] == "deny"
    for later in (m(7), m(20), m(38), m(39), h(2)):   # its clock put right, and no fetch since
        assert three.hook("beta", NOW + later)[0] == "deny", later


def test_an_allow_typed_after_this_machines_clock_stepped_back_is_sent(two):  # noqa: F811
    kept = dict(two.keystores["alpha"])
    two.keystores["alpha"].clear()
    two.allow("alpha", 6, "critical", at=NOW + m(3))   # not sent, and dated later than what comes
    two.keystores["alpha"].update(kept)
    _, said = two.allow("alpha", 1, "wave_quota", at=NOW)
    assert said["sent"], said["why"]
    assert two.lines("alpha")[-1]["at"] == "2026-11-04T09:03:00.000Z"
    two.fetch("beta")
    assert two.hook("beta", NOW + m(4)) is None


def test_a_lift_typed_here_under_a_wrong_clock_can_be_ended_from_elsewhere(two):  # noqa: F811
    two.keystores["alpha"].clear()
    two.allow("alpha", 2, "critical", at=NOW + timedelta(days=30))
    assert two.hook("alpha") is None   # as with the machine scope
    two.allow("beta", 0, at=NOW + m(1))
    two.fetch("alpha")
    assert two.hook("alpha", NOW + m(2))[0] == "deny"


# --- 24 hours after it was made, each check until its own end ---

def test_another_allow_never_renews_a_lift(two):  # noqa: F811
    two.allow("alpha", 72, "critical")
    two.fetch("beta")
    for name in ("alpha", "beta"):
        assert two.hook(name, NOW + h(23)) is None and two.hook(name, NOW + h(25))[0] == "deny"
    two.allow("alpha", 1, "warn", at=NOW + h(26))
    two.fetch("beta")
    for name in ("alpha", "beta"):
        assert two.hook(name, NOW + h(26) + m(1))[0] == "deny"
        assert two.hook(name, NOW + h(26) + m(1), pct=85) is None


def test_a_lift_kept_from_an_allow_that_was_not_sent_is_bounded_from_when_it_was_made(two):  # noqa: F811
    kept = dict(two.keystores["alpha"])
    two.keystores["alpha"].clear()
    two.allow("alpha", 72, "critical")
    assert two.hook("alpha", NOW + h(19)) is None   # this machine only, as with the machine scope
    two.allow("alpha", 1, "warn", at=NOW + h(20))
    two.keystores["alpha"].update(kept)
    _, said = two.allow("alpha", 1, "warn", at=NOW + h(22))
    assert said["sent"]
    two.fetch("beta")
    for name in ("alpha", "beta"):
        assert two.hook(name, NOW + h(22) + m(1)) is None and two.hook(name, NOW + h(25))[0] == "deny"


def test_the_24_hours_run_from_when_each_allow_was_typed_whatever_its_line_says(two):  # noqa: F811
    rec = line(until=NOW + h(1), checks=["warn"])
    rec["checks"]["critical"] = line(at=NOW - h(30), until=NOW + h(9))["checks"]["critical"]
    two.write("alpha", rec, "alpha")   # no line of this engine's: it bounds what it carries
    two.fetch("beta")
    assert two.hook("beta", NOW + m(1))[0] == "deny" and two.hook("beta", NOW + m(1), pct=85) is None


def test_a_lift_that_was_sent_holds_no_longer_here_once_its_line_is_gone(two):  # noqa: F811
    two.allow("alpha", 48, "critical", "memory")
    two.keys.pop("alpha")
    two.save()
    assert two.hook("alpha", NOW + h(23)) is None and two.hook("alpha", NOW + h(30))[0] == "deny"


def test_a_lift_not_sent_that_is_past_its_24_hours_keeps_no_other_from_being_sent(two):  # noqa: F811
    kept = dict(two.keystores["alpha"])
    two.keystores["alpha"].clear()
    two.allow("alpha", 48, "critical")
    two.keystores["alpha"].update(kept)
    _, said = two.allow("alpha", 1, "wave_quota", at=NOW + h(30))
    assert said["sent"], said["why"]
    assert list(two.lines("alpha")[-1]["checks"]) == ["wave_quota"]


def test_a_long_lift_of_the_machines_own_checks_lengthens_no_quota_lift(two):  # noqa: F811
    two.allow("alpha", 72, "memory")
    two.allow("alpha", 1, "critical", at=NOW + h(1))
    two.fetch("beta")
    for name in ("alpha", "beta"):
        assert two.hook(name, NOW + h(1) + m(1)) is None and two.hook(name, NOW + h(3))[0] == "deny"


def test_a_longer_lift_of_another_check_lengthens_no_critical_one(two):  # noqa: F811
    two.allow("alpha", 2, "critical")
    two.allow("alpha", 5, "wave_quota", at=NOW + h(1))
    two.allow("alpha", 5, "memory", at=NOW + h(1))
    two.fetch("beta")
    for name in ("alpha", "beta"):
        assert two.hook(name, NOW + m(119)) is None and two.hook(name, NOW + h(3))[0] == "deny"


def test_a_later_allow_of_the_machines_own_checks_keeps_the_later_end(two, monkeypatch):  # noqa: F811
    """As with one machine, and docs/guards.md says it: allow.json has one ``until`` for this machine's checks."""
    two.allow("alpha", 12, "critical")
    two.fetch("beta")
    two.allow("beta", 1, "warn")
    rec, _ = two.allow("beta", 1, "memory")
    assert rec["until"] == "2026-11-04T21:00:00Z"


def test_the_scope_put_back_to_machine_lifts_until_the_files_own_end(two):  # noqa: F811
    """As docs/guards.md says: what allow.json names holds until its ``until``; --hours 0 ends it."""
    two.allow("alpha", 1, "critical")
    two.fetch("beta")
    two.allow("beta", 72, "memory")
    two.allow("beta", 1, "warn")
    assert two.hook("beta", NOW + h(2))[0] == "deny"
    del two.config["usage"]
    two.save()
    assert two.hook("beta", NOW + h(50)) is None
    with two.on("beta"):
        governor.allow(0, now=NOW + h(50))
    assert two.hook("beta", NOW + h(50))[0] == "deny"


# --- another account ---

@pytest.mark.parametrize("theirs, lifted", [("main", True), ("work", False), ("", True)])
def test_a_lift_holds_for_its_own_account_only(two, theirs, lifted):  # noqa: F811
    seat(two, "alpha", "main")
    seat(two, "beta", theirs)
    _, said = two.allow("alpha", 2, "critical")
    two.fetch("beta")
    assert (two.hook("beta") is None) is lifted
    assert accountlift.told(said, 2).startswith("account main: critical, warn lifted until ")
    two.allow("beta", 0, at=NOW + m(1))
    two.fetch("alpha")
    assert (two.hook("alpha", NOW + m(2)) is None) is not lifted   # an end of another account ends nothing here


@pytest.mark.parametrize("sent", [True, False])
def test_what_allow_json_keeps_of_a_lift_never_follows_the_machine_to_another_account(three, sent):
    for name, account in (("alpha", "main"), ("beta", "main"), ("gamma", "work")):
        seat(three, name, account)
    three.allow("alpha", 6, "critical")
    three.fetch("beta")
    kept = dict(three.keystores["beta"])
    if not sent:
        three.keystores["beta"].clear()
    _, said = three.allow("beta", 1, "warn", "memory", at=NOW + m(1))
    assert said["sent"] is sent and three.hook("beta", NOW + m(2)) is None
    seat(three, "beta", "work")
    assert three.hook("beta", NOW + m(3))[0] == "deny"
    three.keystores["beta"].update(kept)
    rec, said = three.allow("beta", 1, "wave_quota", at=NOW + m(4))
    assert said["sent"] and list(said["checks"]) == ["wave_quota"]
    assert sorted(rec["checks"]) == ["memory", "wave_quota"]   # its own checks stay
    three.fetch("gamma")
    for name in ("beta", "gamma"):
        assert three.hook(name, NOW + m(5))[0] == "deny"


@pytest.mark.parametrize("before, after", [("main", "main"), ("main", ""), ("", "work")])
def test_what_allow_json_keeps_holds_for_its_account_and_for_one_not_declared(two, before, after):  # noqa: F811
    seat(two, "beta", before)
    two.keystores["beta"].clear()
    two.allow("beta", 2, "critical")
    seat(two, "beta", after)
    assert two.hook("beta", NOW + m(1)) is None


# --- a git that never answers, a file that cannot be written ---

def _hung(argv, *a, timeout=None, **k):
    time.sleep(min(timeout or 3, 3))
    raise subprocess.TimeoutExpired(argv, timeout)


@pytest.mark.parametrize("remote", ["origin", "url"])
def test_a_git_that_never_answers_holds_the_hook_a_moment_only(two, monkeypatch, remote):  # noqa: F811
    monkeypatch.setattr(accountlift, "LOOK", 0.5)
    if remote == "origin":
        del two.config["coordination"]["stream"]["remote"]
        two.save()
    else:
        two.fetch("beta")   # a moved state.json: the derived file is to be built again
    two.quota("beta", 97)
    monkeypatch.setattr(subprocess, "run", _hung)
    t = time.monotonic()
    assert two.hook("beta")[0] == "deny"
    assert time.monotonic() - t < 2.5


def test_an_ordinary_look_runs_no_git_and_a_first_one_makes_no_store(two, monkeypatch):  # noqa: F811
    del two.config["coordination"]["stream"]["remote"]
    two.save()
    subprocess.run(["git", "init", "--quiet", str(two.root)], check=True)
    assert two.hook("beta")[0] == "deny" and not (two.tmp / "home-beta" / "stream" / "local").exists()
    subprocess.run(["git", "-C", str(two.root), "remote", "add", "origin", str(two.remote)], check=True)
    assert two.hook("beta")[0] == "deny"
    assert not (store_home(two, "beta") / "repo.git").exists()   # the fetch it started makes it
    two.allow("alpha", 2, "critical")
    two.fetch("beta")
    assert two.hook("beta") is None
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail(f"ran {a}"))
    assert two.hook("beta", NOW + m(1)) is None


def test_a_fetch_that_cannot_be_noted_leaves_the_lift_that_was_read(two):  # noqa: F811
    two.allow("alpha", 2, "critical")
    two.fetch("beta")
    assert two.hook("beta") is None
    note = store_home(two, "beta") / "allow-fetch"
    if note.exists():
        note.unlink()
    note.mkdir()
    os.utime(note, (1_700_000_000, 1_700_000_000))
    forget_the_fetch(two, "beta")
    assert two.hook("beta") is None


def test_a_state_file_that_cannot_be_replaced_keeps_nothing_from_being_sent(two, monkeypatch):  # noqa: F811
    real = os.replace

    def refused(src, dst, **k):
        if os.path.basename(dst) == "state.json":
            raise PermissionError(13, "in use", str(dst))
        return real(src, dst, **k)
    with monkeypatch.context() as mp:
        mp.setattr(os, "replace", refused)
        _, said = two.allow("alpha", 2, "critical")
    assert said["sent"], said["why"]
    assert not [f for f in store_home(two, "alpha").iterdir() if f.name.endswith(".tmp")]
    two.fetch("beta")
    assert two.hook("beta") is None and two.hook("alpha") is None
    two.allow("alpha", 6, "critical", at=NOW + m(1))
    with monkeypatch.context() as mp:   # beta's own fetch, not noted: its allow adds to what it brought all the same
        mp.setattr(os, "replace", refused)
        _, said = two.allow("beta", 1, "wave_quota", at=NOW + m(2))
    assert said["checks"]["critical"] == "2026-11-04T15:01:00.000Z"


def test_fetches_that_end_at_once_each_note_theirs(two):  # noqa: F811
    failed = []
    with two.on("alpha"):
        st = two.store()

        def note():
            for _ in range(60):
                try:
                    stream._note(st, fetched=stream.iso())
                except OSError as exc:
                    failed.append(exc)
        threads = [threading.Thread(target=note) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not failed and stream.state(st)["fetched"]


def test_the_mark_of_an_end_that_cannot_be_written_never_stops_the_command(two, monkeypatch):  # noqa: F811
    two.allow("alpha", 2, "critical")
    (two.tmp / "home-alpha" / "usage" / "allow-ended.jsonl").mkdir()
    _, said = two.allow("alpha", 0, at=NOW + m(1))
    assert said["sent"] and two.hook("alpha", NOW + m(2))[0] == "deny"


def test_the_end_a_hook_notes_waits_a_moment_only_for_its_files_lock(two, monkeypatch):  # noqa: F811
    monkeypatch.setattr(accountlift, "KEEP", 0.1)
    two.allow("alpha", 6, "critical")
    two.allow("beta", 0, at=NOW + h(1))
    two.fetch("alpha")
    two.quota("alpha", 97, NOW + h(1))
    usage = two.tmp / "home-alpha" / "usage"
    fd = os.open(usage / timing.LOCK_NAME, os.O_RDWR | os.O_CREAT)   # another process holds it
    try:
        assert timing._try_lock(fd)
        t = time.monotonic()
        assert two.hook("alpha", NOW + h(1) + m(1))[0] == "deny"
        assert time.monotonic() - t < timing.LOCK_TIMEOUT
    finally:
        os.close(fd)
    assert '"machine":"beta"' in (usage / "allow-ended.jsonl").read_text(encoding="utf-8")   # written all the same


# --- the fetch ---

def test_a_call_made_meanwhile_waits_for_the_fetch_already_running(two, monkeypatch):  # noqa: F811
    two.allow("alpha", 2, "critical")
    home = store_home(two, "beta")
    home.mkdir(parents=True)
    (home / "allow-fetch").write_text("", encoding="utf-8")   # another hook has just started one
    monkeypatch.setattr(accountlift, "WAIT", 30.0)
    slept(monkeypatch, lambda s: stream.fetch(two.store()))   # it ends while this one waits
    assert two.hook("beta") is None and two.fetches == []


def test_the_wait_for_a_fetch_ends_with_the_look(two, monkeypatch):  # noqa: F811
    monkeypatch.setattr(accountlift, "WAIT", 30.0)
    monkeypatch.setattr(accountlift, "LOOK", 0.5)
    t = time.monotonic()
    assert two.hook("beta")[0] == "deny" and len(two.fetches) == 1
    assert time.monotonic() - t < 15


def test_the_owners_variable_waits_for_no_fetch(two, monkeypatch):  # noqa: F811
    monkeypatch.setattr(accountlift, "WAIT", 5.0)
    slept(monkeypatch, lambda s: pytest.fail("waited"))
    monkeypatch.setenv("BRAIN_GUARD_ALLOW", "usage")
    assert two.hook("beta") is None and len(two.fetches) == 1


def noted(fl, at):
    """A fetch of beta's noted at ``at``, on the clock that stamps the files."""
    note = store_home(fl, "beta") / "allow-fetch"
    note.parent.mkdir(parents=True)
    note.write_text("", encoding="utf-8")
    os.utime(note, (at, at))
    return note


@pytest.mark.parametrize("ms", [10, 16, 20])
def test_a_fetch_noted_a_hair_after_now_was_just_asked_for(two, monkeypatch, ms):  # noqa: F811
    """Windows before Python 3.13: time.time() moves by 15.6 ms steps, so a note written a moment ago is stamped ahead
    of it. No second fetch, and the first one is waited for no longer than WAIT. The hook's clock is stopped here."""
    now, waits = time.time(), []
    noted(two, now + ms / 1000)
    monkeypatch.setattr(accountlift, "time", SimpleNamespace(time=lambda: now, monotonic=time.monotonic))
    monkeypatch.setattr(accountlift, "WAIT", 3.0)
    monkeypatch.setattr(accountlift.Account, "_came", lambda self, left: waits.append(left))
    assert two.hook("beta")[0] == "deny" and two.fetches == [] and waits == [3.0]


def test_a_note_far_ahead_of_a_clock_set_back_stops_no_fetch(two):  # noqa: F811
    note = noted(two, time.time() + 3600)
    assert two.hook("beta")[0] == "deny" and len(two.fetches) == 1
    assert note.stat().st_mtime < time.time() + 60   # noted again, at the time it is now: the minute counts from it
    assert two.hook("beta")[0] == "deny" and len(two.fetches) == 1


def test_a_brain_of_one_machine_fetches_nothing(fleet):  # noqa: F811
    fleet.key("alpha")
    assert fleet.hook("alpha")[0] == "deny" and fleet.fetches == []


def test_the_fetch_is_the_brains_wherever_the_session_works(two):  # noqa: F811
    elsewhere = two.tmp / "elsewhere"
    elsewhere.mkdir()
    two.quota("beta", 97)
    with two.on("beta"):
        assert governor.decide({"session_id": "s", "cwd": str(elsewhere), "tool_name": "Agent", "tool_input": {}}, NOW)
    assert two.fetches == [[str(two.root)]]


def test_the_detached_fetch_brings_the_lift(two):  # noqa: F811
    probe = subprocess.run([sys.executable, "-I", "-c", "import research_graph, yaml"], capture_output=True)
    if probe.returncode:
        pytest.skip("the engine is not installed: a detached process reads no PYTHONPATH")
    two.allow("alpha", 2, "critical")
    assert two.hook("beta")[0] == "deny"
    with two.on("beta"):
        r = subprocess.run(msg.fetch_argv(two.fetches[0][0]), capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert two.hook("beta") is None


# --- what the owner is told ---

def test_the_command_and_the_guard_name_the_end_that_is_applied(two, monkeypatch, capsys):  # noqa: F811
    run(two, monkeypatch, capsys, "alpha", NOW, "allow", "--check", "critical", "--hours", "2")
    first, second = run(two, monkeypatch, capsys, "alpha", NOW + h(1), "allow", "--hours", "5").splitlines()
    assert first.startswith("usage guard lifted for memory, sessions, brainstorms until 2026-11-04T15:00:00Z")
    assert second == ("account: nothing to send: these checks measure this machine only; in force: critical, warn "
                      "until 2026-11-04 11:00 UTC, from alpha")
    two.quota("alpha", 97, NOW + m(121))
    out = run(two, monkeypatch, capsys, "alpha", NOW + m(121), "guard")
    assert "  override  memory, sessions, brainstorms until 2026-11-04T15:00:00Z\n" in out
    assert "  account   none\n" in out and "agent      deny (critical)" in out


def test_a_lift_cut_to_24_hours_is_said_with_that_end(two, monkeypatch, capsys):  # noqa: F811
    out = run(two, monkeypatch, capsys, "alpha", NOW, "allow", "--check", "critical", "--hours", "72")
    assert out == ("account: critical, warn lifted until 2026-11-05 09:00 UTC; sent, beta will see it at their next "
                   "fetch\n")
    two.quota("alpha", 97)
    out = run(two, monkeypatch, capsys, "alpha", NOW + m(1), "guard")
    assert "  override  none\n" in out
    assert "  account   critical, warn until 2026-11-05 09:00 UTC, from alpha\n" in out and "2026-11-07" not in out


def test_the_command_names_no_check_ended_elsewhere(two, monkeypatch, capsys):  # noqa: F811
    two.allow("alpha", 6, "critical")
    two.allow("beta", 0, at=NOW + h(1))   # alpha has not read it
    out = run(two, monkeypatch, capsys, "alpha", NOW + h(2), "allow", "--check", "warn", "--hours", "1")
    assert "critical" not in out and "account: warn lifted until 2026-11-04 12:00 UTC; sent" in out
    rec = json.loads(run(two, monkeypatch, capsys, "alpha", NOW + h(2), "allow", "--check", "warn", "--hours", "1",
                         "--json"))
    assert rec["checks"] == ["warn"] and list(rec["account"]["checks"]) == ["warn"]


def test_a_lift_that_was_not_sent_is_said_with_this_machines_end(two, monkeypatch, capsys):  # noqa: F811
    two.keystores["alpha"].clear()
    out = run(two, monkeypatch, capsys, "alpha", NOW, "allow", "--check", "critical", "--hours", "1")
    assert out.startswith("account: critical, warn lifted until 2026-11-04 10:00 UTC; not sent, it holds on this "
                          "machine only (no signing key on this machine")
    two.quota("alpha", 97)
    assert "  account   critical, warn until 2026-11-04 10:00 UTC, on this machine only\n" in run(
        two, monkeypatch, capsys, "alpha", NOW + m(1), "guard")


def test_a_lift_sent_without_reading_the_others_says_that_it_replaces_them(two, monkeypatch):  # noqa: F811
    two.allow("alpha", 6, "critical")
    with monkeypatch.context() as mp:
        fetch_fails(mp)
        _, said = two.allow("beta", 1, "warn", at=NOW + h(1))
    assert said["sent"] and "could not be read first: this lift replaces theirs" in accountlift.told(said, 1)
    two.fetch("alpha")
    assert two.hook("alpha", NOW + h(1) + m(1))[0] == "deny"   # the latest word wins
    _, said = two.allow("beta", 1, "warn", at=NOW + h(2))
    assert "could not be read" not in accountlift.told(said, 1)
    with monkeypatch.context() as mp:
        fetch_fails(mp)
        _, said = two.allow("beta", 0, at=NOW + h(3))
    assert "the lift ended; sent, alpha will see it" in (told := accountlift.told(said, 0))
    assert "could not be read first: one made on a clock ahead" in told and "replaces" not in told


def test_an_end_typed_with_no_network_says_that_a_clock_ahead_may_still_lift(two):  # noqa: F811
    two.allow("alpha", 2, "critical", at=NOW + h(1))   # alpha's clock is an hour ahead; beta has not read it
    with unreachable(two):
        _, said = two.allow("beta", 0, at=NOW + m(1))
    told = accountlift.told(said, 0)
    assert "the end not sent, it holds on this machine only (" in told
    assert told.endswith("; the other machines' lifts could not be read first: one made on a clock ahead of this "
                         "machine's may still hold, type it again once the remote answers")
    two.keystores["beta"].clear()   # read, and not sent for another reason
    assert "could not be read" not in accountlift.told(two.allow("beta", 0, at=NOW + m(2))[1], 0)


def test_an_end_typed_on_a_machine_with_no_declared_key_ends_a_lift_dated_ahead_here(two):  # noqa: F811
    two.allow("alpha", 2, "critical", at=NOW + h(1))   # alpha's clock is an hour ahead; beta has not read it
    two.keys.pop("beta")
    two.save()
    with unreachable(two):
        told = accountlift.told(two.allow("beta", 0, at=NOW)[1], 0)
    assert "declares no key for beta" in told and "the other machines' lifts could not be read first" in told
    told = accountlift.told(two.allow("beta", 0, at=NOW + m(1))[1], 0)
    assert "declares no key for beta" in told and "could not be read" not in told
    two.fetch("beta")
    assert two.hook("beta", NOW + m(58))[0] == "deny" and two.lines("beta")[-1]["machine"] == "alpha"


def test_an_end_typed_on_the_only_machine_says_nothing_of_others(fleet):  # noqa: F811
    fleet.key("alpha")
    with unreachable(fleet):
        told = accountlift.told(fleet.allow("alpha", 0)[1], 0)
    assert "the end not sent, it holds on this machine only (" in told and "other machines" not in told


def test_the_guard_says_when_there_is_no_stream_to_read(two, monkeypatch, capsys):  # noqa: F811
    two.config["coordination"]["stream"]["sync"] = "off"
    two.save()
    two.allow("alpha", 1, "critical")
    out = run(two, monkeypatch, capsys, "alpha", NOW, "guard")
    assert "  account   no stream to read (coordination.stream): this machine's override alone decides; critical, " \
           "warn until 2026-11-04 10:00 UTC, on this machine only\n" in out


def test_the_end_of_a_lift_is_in_the_ledger_of_both_machines(two):  # noqa: F811
    two.allow("alpha", 6, "critical", reason="finish the demo")
    two.fetch("beta")
    assert two.hook("beta") is None
    two.allow("beta", 0, at=NOW + h(1), reason="enough")
    here = [r for r in two.ledger("beta") if r["check"] == "allow"]
    assert [(r["decision"], r["from"], r["reason"]) for r in here] == [
        ("allowed", "alpha", "finish the demo"), ("ended", "alpha", "enough")]
    two.fetch("alpha")
    assert two.hook("alpha", NOW + h(1) + m(1))[0] == "deny" and two.hook("alpha", NOW + h(1) + m(2))[0] == "deny"
    there = [r for r in two.ledger("alpha") if r["check"] == "allow" and r["decision"] == "ended"]
    assert [(r["from"], r["reason"], r["until"], r["why"]) for r in there] == [
        ("beta", "enough", "2026-11-04T10:00:00.000Z", "ended")]


def test_a_lift_already_over_when_it_is_first_read_is_no_line_of_the_ledger(two):  # noqa: F811
    two.allow("alpha", 2, "critical")
    two.allow("alpha", 6, "warn", at=NOW + m(1))
    two.fetch("beta")
    assert two.hook("beta", NOW + h(3))[0] == "deny"
    row, = [r for r in two.ledger("beta") if r["check"] == "allow"]
    assert (row["checks"], row["until"]) == (["warn"], "2026-11-04T15:01:00.000Z")   # what is left of it
    two.allow("alpha", 1, "critical", at=NOW + h(7))
    two.fetch("beta")
    assert two.hook("beta", NOW + h(9))[0] == "deny"
    assert len([r for r in two.ledger("beta") if r["check"] == "allow"]) == 1


def test_the_ledger_names_the_checks_an_end_ended_here_only(two):  # noqa: F811
    two.allow("alpha", 6, "critical")
    two.fetch("beta")
    with unreachable(two):
        two.allow("beta", 0, at=NOW + h(1))
    two.allow("alpha", 1, "warn", at=NOW + h(2))   # its line still names critical, which beta ended
    two.fetch("beta")
    two.allow("beta", 0, at=NOW + h(2) + m(5))
    ended = [r["checks"] for r in two.ledger("beta") if r["check"] == "allow" and r["decision"] == "ended"]
    assert ended == [["critical", "warn"], ["warn"]]


def test_the_guard_says_this_machines_own_lift_when_it_is_the_longer(two, monkeypatch, capsys):  # noqa: F811
    two.allow("beta", 1, "critical")
    two.fetch("alpha")
    two.keystores["alpha"].clear()
    two.allow("alpha", 6, "critical", at=NOW + m(1))
    two.quota("alpha", 97)
    assert "  account   critical, warn until 2026-11-04 15:01 UTC, on this machine only\n" in run(
        two, monkeypatch, capsys, "alpha", NOW + m(2), "guard")


def test_a_machine_names_the_others_only(two):  # noqa: F811
    two.allow("alpha", 2, "warn")
    assert two.hook("alpha", pct=85) is None
    rows = two.ledger("alpha")
    assert not [r for r in rows if "from" in r or "lift" in r]
    assert "The account's lift" not in two.hook("alpha")[1]   # its own word is no news
    two.allow("alpha", 0, at=NOW + h(1))
    assert "The account's lift" not in two.hook("alpha", NOW + h(1) + m(1))[1]
    two.fetch("beta")
    assert "was ended on alpha" in two.hook("beta", NOW + h(2))[1]
    assert "The account's lift" not in two.hook("beta", NOW + h(26))[1]   # nor is an end of the day before


def test_a_long_reason_is_cut_at_both_ends(two):  # noqa: F811
    two.allow("alpha", 2, "critical", reason="word " * 100)
    assert len(two.lines("alpha")[-1]["reason"]) == accountlift.REASON_MAX
    two.write("alpha", line(at=NOW + m(1), checks=["warn"], reason="x" * 900), "alpha")
    two.fetch("beta")
    text = two.hook("beta", NOW + m(2))[1]
    assert "x" * accountlift.REASON_MAX in text and "x" * (accountlift.REASON_MAX + 1) not in text


def test_a_configuration_that_cannot_be_read_holds_no_allow(two, monkeypatch):  # noqa: F811
    def broken(cwd):
        raise SystemExit("brain: config.json")
    monkeypatch.setattr(governor, "settings", broken)
    assert usage_cmd._allow_scope() == "machine"
