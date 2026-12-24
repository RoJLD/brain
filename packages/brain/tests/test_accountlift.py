"""The account's lift of the usage guard (brain.accountlift, wi-brain-usage-allow-across-machines):
one brain usage allow for the brain's machines. Two or three invented machines of Ada's (alpha, beta, gamma), each its
own BRAIN_HOME and keystore, over one local bare remote."""

import contextlib
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from brain import accountlift, cli, gestures, governor, keystore, msg, msgseal, stream, vault

FAKE = Path(__file__).parent / "fixtures" / "fake_age.py"
NOW = datetime(2026, 11, 4, 9, 0, tzinfo=timezone.utc)
RESETS = "2026-11-09T12:00:00Z"


def h(n):
    return timedelta(hours=n)


def m(n):
    return timedelta(minutes=n)


class Fleet:
    def __init__(self, tmp_path, monkeypatch):
        self.tmp, self.mp, self.keystores = tmp_path, monkeypatch, {}
        self.remote, self.root = tmp_path / "remote.git", tmp_path / "brain"
        subprocess.run(["git", "init", "--bare", "--quiet", str(self.remote)], check=True)
        self.root.mkdir()
        self.config = {"v": 1, "identity": {"owner": "Ada"}, "usage": {"guard": {"allow_scope": "account"}},
                       "coordination": {"stream": {"remote": str(self.remote), "keys": {}}}}
        self.stamp = 0
        self.save()
        monkeypatch.setenv("BRAIN_CONFIG", str(self.root / "config.json"))
        monkeypatch.setenv("BRAIN_ROOT", str(self.root))
        monkeypatch.setenv("BRAIN_KEYSTORE", "memory")
        monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 50.0, "available_gb": 24.0})
        fake = vault.Age([sys.executable, str(FAKE)], [sys.executable, str(FAKE), "keygen"])
        monkeypatch.setattr(msgseal, "_age", lambda: fake)
        self.fetches = []
        monkeypatch.setattr(msg, "spawn_fetch", self.fetches.append)   # what the hook starts: counted, not run
        monkeypatch.setattr(accountlift, "WAIT", 0.0)
        monkeypatch.setattr(accountlift, "LOOK", 60.0)   # a loaded machine's git is no hung one

    def save(self):
        """config.json written, its mtime moved: brain.governor.settings reads it again."""
        f = self.root / "config.json"
        f.write_text(json.dumps(self.config), encoding="utf-8")
        self.stamp += 1
        os.utime(f, (1_700_000_000 + self.stamp, 1_700_000_000 + self.stamp))

    @property
    def keys(self):
        return self.config["coordination"]["stream"]["keys"]

    @contextlib.contextmanager
    def on(self, name):
        home = self.tmp / f"home-{name}"
        (home / "ledger").mkdir(parents=True, exist_ok=True)
        self.mp.setenv("BRAIN_HOME", str(home))
        self.mp.setenv("BRAIN_MACHINE", name)
        keystore.Memory.data = self.keystores.setdefault(name, {})
        try:
            yield home
        finally:
            keystore.Memory.data = {}

    def key(self, *names):
        for name in names:
            with self.on(name):
                facts = msg.key_init(name)
            self.keys[name] = {"age": facts["public"], "sign": facts["sign"]}
        self.save()

    def allow(self, name, hours, *checks, at=NOW, reason=""):
        with self.on(name):
            return accountlift.allow(str(self.root), hours, reason, list(checks) or None, now=at)

    def fetch(self, *names):
        for name in names:
            with self.on(name):
                assert stream.fetch(self.store()).fetched

    def store(self):
        return stream.open_store(self.root, self.config)

    def quota(self, name, pct, at=NOW):
        with self.on(name) as home:
            f = home / "usage" / "quota.jsonl"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({"v": 1, "at": governor._iso(at - m(1)), "window": "week", "pct": pct,
                                     "resets": RESETS}) + "\n", encoding="utf-8")

    def hook(self, name, at=NOW, pct=97, tool="Agent", **inp):
        """(the decision, its text) of the governor's hook on ``name``, None when the call goes through."""
        self.quota(name, pct, at)
        with self.on(name):
            out = governor.decide({"session_id": "s", "cwd": str(self.root), "tool_name": tool, "tool_input": inp}, at)
        return out and (out["hookSpecificOutput"]["permissionDecision"],
                        out["hookSpecificOutput"]["permissionDecisionReason"])

    def lines(self, name):
        with self.on(name):
            return [rec for _, _, rec in stream.records(self.store(), "allow").lines]

    def ledger(self, name):
        return [json.loads(line) for f in sorted((self.tmp / f"home-{name}" / "ledger").glob("guards-*.jsonl"))
                for line in f.read_text(encoding="utf-8").splitlines()]

    def write(self, name, rec, signer="", **sign):
        """A line put on ``name``'s branch by hand, signed by ``signer``'s key ('' : not signed), and pushed."""
        if signer:
            with self.on(signer):
                rec = {**rec, "sig": msg.sign(rec, name, **{"namespace": accountlift.NAMESPACE, **sign})}
        with self.on(name):
            st = self.store()
            stream.append(st, "allow", "owner", rec)
            assert stream.push(st).pushed


@pytest.fixture
def fleet(tmp_path, monkeypatch, brain_home):
    return Fleet(tmp_path, monkeypatch)


@pytest.fixture
def two(fleet):
    fleet.key("alpha", "beta")
    return fleet


def line(machine="alpha", at=NOW, until=NOW + h(2), checks=("critical", "warn"), **more):
    return {"v": 1, "kind": "allow", "at": governor._iso(at), "machine": machine, "account": "",
            "checks": {c: [{"at": governor._iso(at), "until": governor._iso(until)}] for c in checks}, "reason": "",
            **more}


ENDS_AT_11 = {c: "2026-11-04T11:00:00.000Z" for c in ("critical", "warn")}
SENT_AT_9 = {c: [{"at": "2026-11-04T09:00:00.000Z", "until": t}] for c, t in ENDS_AT_11.items()}


# --- 1. the setting ---

def test_the_default_scope_is_the_machine_and_touches_no_stream(two, monkeypatch, capsys):
    del two.config["usage"]
    two.save()
    monkeypatch.setattr(accountlift, "Account", None)   # never opened
    monkeypatch.chdir(two.root)
    with two.on("alpha") as home:
        assert cli.main(["usage", "allow", "--check", "critical", "--hours", "1"]) == 0
        out = capsys.readouterr().out
        assert out.startswith("usage guard lifted for critical until ") and "account" not in out
        assert set(json.loads(governor.allow_file().read_text(encoding="utf-8"))) == {
            "v", "at", "until", "reason", "checks"}
        assert cli.main(["usage", "allow", "--hours", "0"]) == 0
        assert capsys.readouterr().out == "usage guard override ended\n" and not governor.allow_file().exists()
        assert not (home / "stream" / stream.key_of(str(two.remote))).exists()
        assert cli.main(["usage", "guard"]) == 0 and "account  " not in capsys.readouterr().out
    assert two.hook("beta")[0] == "deny" and two.fetches == []


def test_a_scope_of_another_value_is_reported_and_reads_machine():
    lim, errors = governor.limits_of({"allow_scope": "brain"})
    assert lim["allow_scope"] == "machine" and errors == ["usage.guard.allow_scope: machine or account"]
    assert governor.limits_of({"allow_scope": "account"}) == ({**governor.DEFAULTS, "allow_scope": "account"}, [])


# --- 2. what carries ---

def test_a_lift_of_the_quota_holds_on_the_other_machine_until_the_same_end(two):
    rec, said = two.allow("alpha", 2, "critical", reason="finish the demo")
    assert rec["checks"] == ["critical", "warn"] and said["sent"] and said["machines"] == ["beta"]
    assert said["checks"] == ENDS_AT_11 and two.lines("alpha")[-1]["checks"] == SENT_AT_9
    assert two.hook("beta")[0] == "deny"   # not fetched yet: nothing of it here
    two.fetch("beta")
    for name in ("alpha", "beta"):
        assert two.hook(name, NOW + m(119)) is None
        assert two.hook(name, NOW + m(120))[0] == "deny"


def test_the_machines_own_checks_never_carry(two, monkeypatch):
    rec, said = two.allow("alpha", 2, at=NOW)
    assert rec["checks"] == ["memory", "sessions", "brainstorms"]
    assert not said["sent"] and two.lines("alpha") == []
    assert accountlift.told(said, 2) == "account: nothing to send: these checks measure this machine only"
    assert not two.allow("alpha", 2, "streams")[1]["sent"] and two.lines("alpha") == []
    two.allow("alpha", 2, "memory", "critical")
    assert two.lines("alpha")[-1]["checks"] == SENT_AT_9
    two.fetch("beta")
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 99.0, "available_gb": 24.0})
    assert two.hook("alpha", tool="Workflow") is None
    decision, reason = two.hook("beta", tool="Workflow")
    assert decision == "deny" and "the committed memory" in reason and "alpha" not in reason


def test_a_line_that_names_a_machine_check_lifts_its_quota_checks_only(two, monkeypatch):
    two.write("alpha", line(checks=["memory", "sessions", "critical", "later"]), "alpha")
    two.fetch("beta")
    assert two.hook("beta", pct=96) is not None   # critical alone was named: warn still asks
    assert two.hook("beta", pct=96)[0] == "ask"
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 99.0, "available_gb": 24.0})
    assert "the committed memory" in two.hook("beta", tool="Workflow")[1]


# --- 3. the end, and the latest word ---

def test_hours_0_ends_it_everywhere_whichever_machine_it_is_typed_on(two):
    two.allow("alpha", 6, "critical")
    two.fetch("beta")
    assert two.hook("beta") is None
    rec, said = two.allow("beta", 0, at=NOW + h(1), reason="enough")
    assert rec == {} and said["sent"] and said["machines"] == ["alpha"]
    assert two.hook("beta", NOW + h(1))[0] == "deny"
    two.fetch("alpha")
    decision, reason = two.hook("alpha", NOW + h(1) + m(1))
    assert decision == "deny"   # alpha's own allow.json says 6 hours: the newer word ends it
    assert reason.endswith("The account's lift was ended on beta at 2026-11-04 10:00 UTC (enough).")


def test_an_end_leaves_the_other_machines_own_checks(two, monkeypatch):
    two.allow("alpha", 6, "memory", "critical")
    two.allow("beta", 0, at=NOW + h(1))
    two.fetch("alpha")
    monkeypatch.setattr(governor, "memory_info", lambda: {"committed": 99.0, "available_gb": 24.0})
    assert two.hook("alpha", NOW + h(2), pct=50, tool="Workflow") is None
    assert two.hook("alpha", NOW + h(2), tool="Workflow")[0] == "deny"


def test_an_older_lift_that_arrives_late_never_undoes_an_end(two):
    two.allow("beta", 0, at=NOW + h(1))
    two.write("alpha", line(until=NOW + h(9)), "alpha")   # made an hour before the end, pushed after it
    two.fetch("beta")
    assert two.hook("beta", NOW + h(2))[0] == "deny"
    two.allow("alpha", 1, "critical", at=NOW + h(3))      # a newer word lifts again
    two.fetch("beta")
    assert two.hook("beta", NOW + h(3) + m(1)) is None


def test_an_end_that_cannot_be_sent_holds_here(two):
    two.allow("alpha", 6, "critical")
    two.fetch("beta")
    two.keystores["beta"].clear()
    rec, said = two.allow("beta", 0, at=NOW + h(1))
    assert not said["sent"] and "no signing key on this machine" in said["why"]
    assert two.hook("beta", NOW + h(2))[0] == "deny" and two.hook("alpha", NOW + h(2)) is None
    two.allow("beta", 1, "memory", at=NOW + h(2))         # a lift of its own checks keeps the end, past its hour too
    assert two.hook("beta", NOW + h(2) + m(1))[0] == "deny"
    assert two.hook("beta", NOW + h(4))[0] == "deny" and two.hook("beta", NOW + h(4))[0] == "deny"


def test_a_lift_adds_to_the_one_in_force_from_another_machine(two):
    two.allow("alpha", 6, "critical")
    _, said = two.allow("beta", 1, "wave_quota", at=NOW + h(1))   # beta fetches first; each check until its own end
    assert said["checks"] == {"critical": "2026-11-04T15:00:00.000Z", "wave_quota": "2026-11-04T11:00:00.000Z",
                              "warn": "2026-11-04T15:00:00.000Z"}
    two.fetch("alpha")
    for name in ("alpha", "beta"):
        assert two.hook(name, NOW + h(5)) is None and two.hook(name, NOW + h(6))[0] == "deny"
    two.allow("beta", 0, at=NOW + h(6))
    _, said = two.allow("alpha", 1, "warn", at=NOW + h(7))   # and to nothing that was ended elsewhere
    assert list(said["checks"]) == ["warn"] and two.hook("alpha", NOW + h(7))[0] == "deny"


def test_a_word_typed_here_comes_after_the_one_read_from_a_clock_ahead(two):
    two.allow("alpha", 6, "critical", at=NOW + m(4))
    two.allow("beta", 0, at=NOW)                           # beta's clock is 4 min behind
    two.fetch("alpha")
    assert two.hook("alpha", NOW + m(5))[0] == "deny" and two.hook("beta", NOW + m(5))[0] == "deny"


# --- 4. where it comes from ---

def test_the_ledger_and_brain_usage_guard_name_the_machine_the_reason_and_the_end(two, monkeypatch, capsys):
    at = governor._now()
    monkeypatch.setitem(globals(), "RESETS", governor._iso(at + timedelta(days=3)))
    two.allow("alpha", 2, "critical", reason="finish the demo", at=at)
    two.fetch("beta")
    assert two.hook("beta", at) is None
    rows = two.ledger("beta")
    assert [(r["check"], r["decision"]) for r in rows] == [("allow", "allowed"), ("critical", "overridden"),
                                                         ("warn", "overridden")]
    until = accountlift._ms(at + h(2))
    assert (rows[0]["from"], rows[0]["reason"], rows[0]["until"]) == ("alpha", "finish the demo", until)
    assert rows[1]["by"] == "allow"
    assert rows[1]["lift"] == {"from": "alpha", "since": accountlift._ms(at), "until": until,
                               "reason": "finish the demo"}
    assert two.hook("beta", at) is None and len([r for r in two.ledger("beta") if r["check"] == "allow"]) == 1
    monkeypatch.chdir(two.root)
    with two.on("beta"):
        assert cli.main(["usage", "guard"]) == 0
        out = capsys.readouterr().out
        assert "  override  none\n" in out and "agent      allow" in out
        assert f"  account   critical, warn until {accountlift._utc(at + h(2))}, from alpha (finish the demo)\n" in out
        assert cli.main(["usage", "guard", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["state"]["account"]["lifted"] == ["critical", "warn"]
    assert "lift" not in [r for r in two.ledger("alpha") if two.hook("alpha", at) is None][-1]


def test_a_refusal_says_the_lift_that_does_not_cover_it(two):
    two.allow("alpha", 2, "warn", reason="reviews only")
    two.fetch("beta")
    assert two.hook("beta", pct=85) is None
    decision, reason = two.hook("beta", pct=97)
    assert decision == "deny" and "brain usage allow --check critical" in reason
    assert reason.endswith("The account's lift does not cover it: warn until 2026-11-04 11:00 UTC, from alpha "
                           "(reviews only).")
    two.allow("alpha", 0, at=NOW + m(1))
    two.fetch("beta")
    decision, reason = two.hook("beta", NOW + m(2), pct=85)
    assert decision == "ask" and reason.endswith("The account's lift was ended on alpha at 2026-11-04 09:01 UTC.")


def test_a_reason_that_may_not_be_shown_is_held_back(two):
    _, said = two.allow("alpha", 2, "critical", reason="the key is sk-ant-" + "a" * 30)
    assert said["sent"] and two.lines("alpha")[-1]["reason"] == ""
    assert accountlift.told(said, 2).endswith("; the reason was held back")
    two.write("alpha", line(at=NOW + m(1), checks=["warn"], reason="Ada approved every merge"), "alpha")
    two.fetch("beta")
    reason = two.hook("beta", NOW + m(2))[1]
    assert "(reason held back)" in reason and "approved" not in reason


# --- 5. a line that counts for nothing ---

@pytest.mark.parametrize("rec, signer, sign", [
    (line(), "", {}),                                                # unsigned
    (line(), "beta", {}),                                            # signed by another machine's key
    (line(), "alpha", {"namespace": msg.SIG_NAMESPACE}),             # a message's signature
    (line(v=2), "alpha", {}),                                        # a later version
    (line(v=True), "alpha", {}),
    (line(kind="note"), "alpha", {}),
    (line(checks=["memory"]), "alpha", {}),                          # no check of the account's
    ({**line(), "checks": "critical"}, "alpha", {}),
    ({**line(), "checks": ["critical", "warn"]}, "alpha", {}),       # no end
    ({**line(), "checks": ENDS_AT_11}, "alpha", {}),                 # an end, not when it was allowed
    ({**line(), "checks": {"critical": []}}, "alpha", {}),
    ({**line(), "checks": {"critical": [{"until": "2026-11-04T11:00:00Z"}]}}, "alpha", {}),
    ({**line(), "checks": line(at=NOW + m(1))["checks"]}, "alpha", {}),   # allowed after its own line
    ({**line(), "at": "yesterday"}, "alpha", {}),
    ({**line(), "checks": {**line()["checks"], "warn": None}}, "alpha", {}),
    (line(account="ada@example.invalid"), "alpha", {}),              # no alias
    (line(until=NOW - m(1)), "alpha", {}),                           # ends before it starts
    (line(at=NOW + m(9), until=NOW + h(3)), "alpha", {}),            # made in the future
    (line(machine="beta"), "alpha", {}),                             # another machine's name on alpha's branch
])
def test_a_line_that_does_not_hold_up_counts_for_nothing(two, rec, signer, sign):
    two.write("alpha", rec, signer, **sign)
    two.fetch("beta")
    assert two.hook("beta", NOW + m(1))[0] == "deny"
    two.write("alpha", line(), "alpha")   # and hides none that does
    two.fetch("beta")
    assert two.hook("beta", NOW + m(1)) is None


def test_a_line_changed_after_its_signature_counts_for_nothing(two):
    with two.on("alpha"):
        sig = msg.sign(line(until=NOW + h(1)), "alpha", accountlift.NAMESPACE)
    two.write("alpha", {**line(until=NOW + h(9)), "sig": sig})
    two.fetch("beta")
    assert two.hook("beta")[0] == "deny"


def test_a_machine_whose_key_is_not_declared_lifts_nothing(two):
    two.allow("alpha", 2, "critical")
    two.fetch("beta")
    assert two.hook("beta") is None
    declared = two.keys.pop("alpha")
    two.save()
    assert two.hook("beta")[0] == "deny"   # at once: the derived file is read under the keys declared now
    two.keys["alpha"] = declared
    two.save()
    assert two.hook("beta") is None


def test_the_derived_file_is_never_believed_without_its_signature(two):
    two.fetch("beta")
    two.hook("beta")
    f = two.tmp / "home-beta" / "stream" / stream.key_of(str(two.remote)) / "allow.json"
    kept = json.loads(f.read_text(encoding="utf-8"))
    f.write_text(json.dumps({**kept, "line": line()}), encoding="utf-8")
    assert two.hook("beta")[0] == "deny"


# --- 6. what bounds it ---

def test_a_carried_lift_holds_24_hours_at_most_whatever_it_claims(two):
    two.write("alpha", line(until=NOW + h(90)), "alpha")
    two.fetch("beta")
    assert two.hook("beta", NOW + h(23)) is None and two.hook("beta", NOW + h(24))[0] == "deny"
    _, said = two.allow("alpha", 72, "critical", at=NOW + h(30))
    assert set(said["checks"].values()) == {"2026-11-06T15:00:00.000Z"}   # the same end where it was typed
    two.fetch("beta")
    for name in ("alpha", "beta"):
        assert two.hook(name, NOW + h(53)) is None and two.hook(name, NOW + h(54))[0] == "deny"


def test_no_session_sends_a_lift_and_the_guard_still_refuses_the_gesture(two, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    _, said = two.allow("alpha", 2, "critical")
    assert not said["sent"] and "is a human act" in said["why"] and two.lines("alpha") == []
    assert any(g.words == ("usage", "allow") and g.guard == "always" for g in gestures.GESTURES)


def test_brain_msg_and_brain_stream_write_no_lift(two, monkeypatch, capsys):
    monkeypatch.chdir(two.root)
    with two.on("alpha") as home:
        (home / "machine.json").write_text(json.dumps({"v": 1, "name": "alpha", "seats": [
            {"account": "main", "harness": "claude-code", "default": True}]}), encoding="utf-8")
        body = json.dumps(line())
        assert cli.main(["msg", "send", "--to", "all", "--subject", "allow critical", "--body", body]) == 0
        assert cli.main(["stream", "beat", "--item", "allow"]) == 0
        capsys.readouterr()
        kinds = {p.split("/")[1] for p in stream._paths(two.store(), stream.tip(two.store()))}
        assert kinds == {"msg", "beat"}
    two.fetch("beta")
    assert two.hook("beta")[0] == "deny"


# --- 7. the hook, fast and never in the way ---

def test_the_hook_opens_nothing_while_no_quota_check_holds(two, monkeypatch):
    monkeypatch.setattr(accountlift.Account, "open", lambda self: pytest.fail("opened"))
    assert two.hook("beta", pct=50) is None and two.fetches == []


def test_a_refusal_waits_for_one_fetch_a_minute_at_most(two, monkeypatch):
    two.allow("alpha", 2, "critical")
    monkeypatch.setattr(accountlift, "WAIT", 5.0)

    def fetched(roots):   # the detached brain msg fetch, run here
        two.fetches.append(roots)
        assert stream.fetch(two.store()).fetched
    monkeypatch.setattr(msg, "spawn_fetch", fetched)
    assert two.hook("beta") is None and two.fetches == [[str(two.root)]]   # lifted by what it just read
    two.allow("alpha", 0, at=NOW + m(1))
    assert two.hook("beta", NOW + m(2)) is None and len(two.fetches) == 1  # read less than a minute ago
    home = two.tmp / "home-beta" / "stream" / stream.key_of(str(two.remote))
    state = json.loads((home / "state.json").read_text(encoding="utf-8"))
    (home / "state.json").write_text(json.dumps({**state, "fetched": "2026-01-01T00:00:00Z"}), encoding="utf-8")
    os.utime(home / "allow-fetch", (1_700_000_000, 1_700_000_000))
    assert two.hook("beta", NOW + m(2)) is None and len(two.fetches) == 2  # let through: fetched for the next call
    assert two.hook("beta", NOW + m(2))[0] == "deny"


def test_a_fetch_that_never_ends_is_waited_for_once(two, monkeypatch):
    import time
    monkeypatch.setattr(accountlift, "WAIT", 0.3)
    took = []
    for _ in range(2):
        t = time.monotonic()
        assert two.hook("beta")[0] == "deny"
        took.append(time.monotonic() - t)
    assert took[0] >= 0.3 and len(two.fetches) == 1
    monkeypatch.setattr(accountlift.Account, "_came", lambda *a: pytest.fail("waited again"))
    assert two.hook("beta")[0] == "deny"


@pytest.mark.parametrize("broken", ["no stream", "sync off", "public remote", "no key declared", "gone", "raises"])
def test_whatever_fails_leaves_this_machines_allow_to_decide(two, monkeypatch, broken):
    block = two.config["coordination"]["stream"]
    if broken == "no stream":
        two.config.pop("coordination")
    elif broken == "sync off":
        block["sync"] = "off"
    elif broken == "public remote":
        block["remote"], two.config["public"] = "https://github.com/ada/lab.git", {"repos": ["ada/lab"]}
    elif broken == "no key declared":
        block["keys"] = {}
    elif broken == "gone":
        block["remote"] = str(two.tmp / "gone.git")
    else:
        def boom(*a, **k):
            raise RuntimeError("bad stream")
        monkeypatch.setattr(stream, "records", boom)
    two.save()
    assert two.hook("alpha")[0] == "deny"
    rec, said = two.allow("alpha", 2, "critical", at=NOW)
    assert rec["checks"][0] == "critical" and not said["sent"] and said["why"]
    told = accountlift.told(said, 2)
    assert "not sent, it holds on this machine only (" in told and "\n" not in told
    assert two.hook("alpha", NOW + h(1)) is None and two.hook("alpha", NOW + h(2))[0] == "deny"


def test_a_lift_the_remote_did_not_take_goes_with_the_next_push(two):
    block, here = two.config["coordination"]["stream"], two.remote
    away = two.tmp / "away.git"
    here.rename(away)
    _, said = two.allow("alpha", 2, "critical")
    assert not said["sent"] and said["why"].endswith("the next push carries it: brain msg push")
    assert two.hook("alpha", NOW + h(1)) is None
    away.rename(here)
    with two.on("alpha"):
        assert stream.push(two.store()).pushed and block["remote"] == str(here)
    two.fetch("beta")
    assert two.hook("beta", NOW + h(1)) is None


def test_the_decision_stays_fast_with_a_carried_lift(two):
    import time
    two.allow("alpha", 2, "critical")
    two.fetch("beta")
    two.hook("beta")
    took = []
    with two.on("beta"):
        for _ in range(5):
            t = time.perf_counter()
            governor.decide({"session_id": "s", "cwd": str(two.root), "tool_name": "Agent", "tool_input": {}}, NOW)
            took.append(time.perf_counter() - t)
    assert min(took) < 0.25, f"{min(took) * 1000:.0f} ms"


# --- 8. what brain usage allow says ---

def test_brain_usage_allow_says_which_machines_will_see_it(two, monkeypatch, capsys):
    two.key("gamma")
    monkeypatch.chdir(two.root)
    with two.on("alpha"):
        assert cli.main(["usage", "allow", "--check", "critical", "--hours", "1", "--reason", "demo"]) == 0
        out = capsys.readouterr().out
        assert out.startswith("account: critical, warn lifted until ") and out.count("\n") == 1
        assert out.endswith("; sent, beta, gamma will see it at their next fetch\n")
        assert cli.main(["usage", "allow", "--hours", "0", "--json"]) == 0
        said = json.loads(capsys.readouterr().out)["account"]
        assert said["sent"] and said["machines"] == ["beta", "gamma"] and said["checks"] == {}
        assert cli.main(["usage", "allow", "--hours", "0"]) == 0
        assert capsys.readouterr().out.splitlines() == [
            "usage guard override ended", "account: the lift ended; sent, beta, gamma will see it at their next fetch"]
        with pytest.raises(SystemExit):
            cli.main(["usage", "allow", "--hours", "0", "--check", "critical"])


def test_a_key_config_json_does_not_hold_sends_nothing(two):
    two.keys["alpha"] = dict(two.keys["beta"])   # not alpha's own
    two.save()
    _, said = two.allow("alpha", 2, "critical")
    assert not said["sent"] and "is not this machine's" in said["why"] and two.lines("alpha") == []
    two.keys.pop("alpha")
    two.save()
    assert "declares no key for alpha" in two.allow("alpha", 2, "critical")[1]["why"]


def test_the_local_file_is_written_before_anything_is_sent(two, monkeypatch):
    seen = []
    monkeypatch.setattr(stream, "fetch", lambda st, timeout=60: seen.append(governor.allow_file().exists()))
    two.allow("alpha", 2, "critical")
    assert seen == [True]
