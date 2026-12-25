"""wi-brain-quota-pools, first slice: the quota forecast, its conversion and its pace read one account, the session's
(brain.quota); what is another account's is left out and said, what names none is counted and said, and the usage
governor never reads a lower percent through an account it cannot tell. Every account and figure is invented."""

import json
from datetime import datetime, timedelta, timezone

import pytest
from test_cost import _history, project, row  # noqa: F401 - project is a fixture

from brain import governor, lots, quota, seat, usage, wavegate

UTC = timezone.utc
NOW = datetime(2026, 11, 6, 6, 0, tzinfo=UTC)
OLD_RESET, NEW_RESET = "2026-11-12T22:00:00Z", "2026-11-09T12:00:00Z"   # two accounts, two weekly windows
PLANS = (("", "Pro"),)


def hours(start: str, n: int, usd: float) -> dict:
    t = datetime.fromisoformat(start).replace(tzinfo=UTC)
    return {(t + timedelta(hours=i)).strftime("%Y-%m-%dT%H"): {"cost": usd} for i in range(n)}


def sess(sid: str, start: str, n: int, usd: float, account: str = "") -> dict:
    return {"session_id": sid, "hours": hours(start, n, usd), "start": start + ":00Z",
            "end": (datetime.fromisoformat(start) + timedelta(hours=n)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            **({"account": account} if account else {})}


def reading(at: str, pct: float, resets: str, account: str = "") -> dict:
    return {"v": 1, "at": at, "window": "week", "pct": pct, "resets": resets, "plan": "Pro",
            **({"account": account} if account else {})}


OLD = [reading(f"2026-11-06T0{h}:00:00Z", 20.0 + 5 * h, OLD_RESET, "old") for h in (1, 2, 3, 4)]
NEW = [reading("2026-11-06T05:30:00Z", 23.0, NEW_RESET, "new")]
# the old account spent $100 an hour for three days; the new one $100 an hour for its last five hours
ROWS = [sess("s-old", "2026-11-03T05:00", 72, 100.0, "old"), sess("s-new", "2026-11-06T01:00", 5, 100.0, "new")]


def fc_of(rows, readings, account, **kw):
    return quota.forecast(rows, readings, NOW, plans=PLANS, account=account, **kw)


# --- the switch of account ---

def test_after_a_switch_the_old_accounts_spending_is_not_the_new_ones():
    fc = fc_of(ROWS, OLD + NEW, "new")
    assert fc["account"] == "new" and fc["readings"] == 1 and fc["resets"] == NEW_RESET
    assert fc["conversion"] is None and "pace" not in fc     # one reading: no pace, and none borrowed
    assert fc["uncalibrated"] == {"plan": "Pro", "n": 1, "needed": 3, "account": "new"}
    assert fc["pct_now"] == 23.0 and fc["level"] == "unknown"
    assert "open no new wave" not in fc["line"] and "Pro on new has 1 of 3" in fc["advice"]
    assert "Pro on new has 1 of 3" in lots.quota_answer(fc, NOW)[1]   # what brain wave plan repeats
    text = "\n".join(quota.render(fc))
    assert "  account   new: $7,200 of old left out" in text and "4 reading(s) of old" in text


def test_each_account_converts_and_paces_with_its_own_rows():
    new = [reading(f"2026-11-06T0{h}:00:00Z", 2.0 * (h - 1), NEW_RESET, "new") for h in (3, 4, 5)]
    fc = fc_of(ROWS, OLD + new, "new")
    assert fc["conversion"]["n"] == 3 and fc["conversion"]["pct_per_usd"] == pytest.approx(0.02)   # 2 % per $100
    assert fc["pct_now"] == pytest.approx(10.0) and fc["pace"]["usd"] == pytest.approx(500.0)
    old = fc_of(ROWS, OLD + new, "old")
    assert old["resets"] == OLD_RESET and old["pace"]["usd"] == pytest.approx(2300.0)   # 05:00 to 05:00, less an hour
    alone = fc_of(ROWS[:1], OLD, "old")
    assert old["conversion"] == alone["conversion"] and old["pace"] == alone["pace"]


def test_an_account_with_no_reading_says_so_and_takes_no_reset_from_another():
    fc = fc_of(ROWS, OLD, "new")
    assert fc["pct_now"] is None and fc["resets"] is None and fc["readings"] == 0 and fc["level"] == "unknown"
    assert "Pro on new has 0 of 3" in fc["line"]


# --- what names no account ---

def test_spending_that_names_no_account_is_counted_and_said():
    new = [reading(f"2026-11-06T0{h}:00:00Z", 2.0 * (h - 1), NEW_RESET, "new") for h in (3, 4, 5)]
    loose = sess("s-x", "2026-11-06T01:00", 5, 10.0)   # a tenth of the account's own: its readings still convert
    fc = fc_of([*ROWS, loose], [*OLD, reading("2026-11-06T05:40:00Z", 1.0, NEW_RESET), *new], "new")
    base = fc_of(ROWS, OLD + new, "new")
    assert fc["pace"]["usd"] == pytest.approx(base["pace"]["usd"] + 50)                # in the pace and the percent
    assert fc["pct_now"] == pytest.approx(base["pct_now"] + 10 * 0.02)
    assert fc["conversion"]["pct_per_usd"] == base["conversion"]["pct_per_usd"]        # never a lower conversion
    text = "\n".join(quota.render(fc))
    assert "$50.00 that names no account counted" in text and "1 reading(s) with no account" in text


def test_a_session_whose_account_is_not_known_counts_everything_and_says_it():
    fc, before = fc_of(ROWS, OLD + NEW, ""), fc_of(
        [{k: v for k, v in r.items() if k != "account"} for r in ROWS],
        [{k: v for k, v in r.items() if k != "account"} for r in OLD + NEW], "")
    for key in ("pct_now", "pace", "resets", "level", "conversion"):
        assert fc[key] == before[key], key
    assert "two_windows" not in fc   # they name two accounts
    assert "account" not in fc and any("this session's account is not known" in x and "new, old" in x
                                       for x in quota.render(fc))


def test_one_account_reads_exactly_as_before():
    rows = [sess("s1", "2026-11-03T05:00", 72, 100.0, "old"), sess("s2", "2026-11-05T05:00", 5, 10.0)]
    mixed = [OLD[0], *({k: v for k, v in r.items() if k != "account"} for r in OLD[1:])]   # some from before seats
    named, bare = fc_of(rows, mixed, "old"), fc_of(rows, mixed, "")
    assert named.pop("account") == "old" and named == bare
    assert not any(x.startswith("  account") for x in quota.render(bare))


def test_one_name_over_two_windows_is_said():
    """A seat that keeps no login gives the new account the old one's name: the readings alone show it."""
    same = [*OLD, reading("2026-11-06T05:30:00Z", 23.0, NEW_RESET, "old")]
    fc = fc_of(ROWS, same, "old")
    assert any("another reset" in x and "brain seat" in x for x in quota.render(fc))
    level, words = lots.quota_answer(fc, NOW)   # the level stays as strict; what brain wave plan repeats says it
    assert level == fc["level"] == "none" and "two weekly windows under one account's name" in words
    later = [reading("2026-11-04T10:00:00Z", 9.0, "2026-11-05T12:00:00Z"), reading("2026-11-06T05:00:00Z", 9.0,
                                                                                  "2026-11-12T12:00:00Z")]
    assert not any("another reset" in x for x in quota.render(fc_of(ROWS, later, "")))   # the next week's window


# --- where the accounts come from ---

@pytest.fixture
def box(monkeypatch, brain_home):
    monkeypatch.setenv("BRAIN_ACCOUNT", "new")
    monkeypatch.setattr(usage, "now_utc", lambda: NOW)
    (brain_home / "usage").mkdir(parents=True, exist_ok=True)
    (brain_home / "sessions").mkdir(parents=True, exist_ok=True)
    return brain_home


def note(home, *readings):
    (home / "usage" / "quota.jsonl").write_text("".join(json.dumps(r) + "\n" for r in readings), encoding="utf-8")


def test_the_rows_take_the_account_their_session_captured(box, monkeypatch):
    note(box, *OLD, *NEW)
    rows = [{k: v for k, v in r.items() if k != "account"} for r in ROWS]
    for sid, acct in (("s-old", "old"), ("s-new", "new")):
        (box / "sessions" / f"{sid}.json").write_text(json.dumps({"account": acct}), encoding="utf-8")
    monkeypatch.setattr(usage, "load", lambda: {r["session_id"]: r for r in rows})
    fc = quota.status_of([], None, NOW, quick=True)
    assert fc["account"] == "new" and fc["accounts"]["others"] == {"old": 7200.0}
    assert fc["accounts"]["loose_usd"] == 0 and quota.load_status()["account"] == "new"
    assert all("account" not in r for r in rows)   # the ledger's rows are left as they are


def test_a_dated_entry_of_the_owner_names_a_row_the_default_seat_never_does(box, monkeypatch):
    monkeypatch.setattr(seat, "declared", lambda: [seat.Seat("box1", "claude-code", "new", default=True)])
    rows = [{k: v for k, v in r.items() if k != "account"} for r in ROWS]
    assert [r["account"] for r in quota.label(rows, OLD, NOW, "new")] == ["", ""]
    dated = {"accounts": [{"alias": "old", "since": "2026-11-01"}, {"alias": "new", "since": "2026-11-06"}]}
    assert [r["account"] for r in quota.label(rows, OLD, NOW, "new", dated)] == ["old", "new"]


def test_the_live_sessions_are_the_accounts_and_their_items_leave_the_queue(project, box):
    led = _history(project)
    end = "2026-11-06T05:55:00Z"
    led.rows += [dict(row("l-new", day="2026-11-06", usd=4.0), end=end, served=[], account="new"),
                 dict(row("l-old", day="2026-11-06", usd=6.0), end=end, served=["wi-one"], account="old")]
    led.items["wi-one"].props["cost_estimate"] = "usd=500"
    note(box, *OLD, *NEW)
    fc = quota.run(led, [project], NOW, plans=PLANS)
    assert fc["account"] == "new" and fc["live"]["sessions"] == 1 and fc["live"]["left_usd"] < 500
    assert "wi-one" not in fc["queue"]["first"]   # served on the other account: taken all the same


def test_one_account_reads_no_snapshot(box, monkeypatch):
    note(box, *NEW)
    monkeypatch.setattr("brain.provenance.captured", lambda _s: pytest.fail("a snapshot read"))
    monkeypatch.setattr(usage, "load", lambda: {"s": sess("s", "2026-11-06T01:00", 5, 20.0)})
    assert "accounts" not in quota.status_of([], None, NOW, quick=True)


def test_a_reading_never_takes_another_accounts_reset(box):
    note(box, *OLD)
    with pytest.raises(quota.QuotaError, match="no reset known"):
        quota.observe(23)
    note(box, *OLD, *NEW, reading("2026-11-06T05:45:00Z", 41.0, OLD_RESET, "old"))
    assert quota.observe(24)["resets"] == NEW_RESET


# --- the guard ---

def guard(home, read, forecast) -> tuple:
    note(home, read)
    (home / "usage" / "quota.json").write_text(json.dumps({"window": "week", "now": "2026-11-06T05:50:00Z",
                                                           "resets": NEW_RESET, **forecast}), encoding="utf-8")
    lim = dict(governor.DEFAULTS)
    q = governor.quota_now(NOW, lim)
    v = governor.verdict({"caps": lim, "quota": q, "kind": "agent", "now": "2026-11-06T06:00:00Z"})
    return q["windows"]["week"], v and v[:2]


@pytest.mark.parametrize("read_on, forecast_of", [("", {}), ("new", {}), ("", {"account": "old"}),
                                                  ("new", {"account": "old"})])
def test_the_guard_never_loosens_through_an_account_it_cannot_tell(box, read_on, forecast_of):
    """A lower forecast, of another account or of one not known, in a window that resets at the same time."""
    week, said = guard(box, reading("2026-11-06T05:30:00Z", 96.0, NEW_RESET, read_on), {"pct_now": 15.0, **forecast_of})
    assert week["pct"] == 96.0 and week["how"] == "read" and said == ("deny", "critical")


def test_the_guard_keeps_a_higher_forecast_unless_it_is_another_accounts(box):
    low = reading("2026-11-06T05:30:00Z", 10.0, NEW_RESET, "new")
    for of in ({}, {"account": "new"}):
        assert guard(box, low, {"pct_now": 96.0, **of})[1] == ("deny", "critical")
    assert guard(box, low, {"pct_now": 96.0, "account": "old"})[1] is None


# --- the guard's figures: the $ per % and the pace, not the percent alone ---

LATE = [reading(f"2026-11-06T0{h}:00:00Z", 2.0 * (h - 1), NEW_RESET, "new") for h in (3, 4, 5)]   # $50 per %


def figures(home, read, fc) -> dict:
    """What the guard reads after the forecast ``fc`` was written and ``read`` noted."""
    note(home, read)
    quota.save_status(fc)
    return governor.quota_now(NOW, dict(governor.DEFAULTS))


def test_the_dollars_per_percent_never_rise_through_another_forecast(box):
    read = reading("2026-11-06T05:30:00Z", 70.0, NEW_RESET, "new")
    rows = [ROWS[0], sess("s-new", "2026-11-06T01:00", 5, 60.0, "new")]
    own = figures(box, read, fc_of(rows, OLD + LATE, "new"))["usd_per_pct"]
    assert own == pytest.approx(30.0)
    for who in ("", "old"):   # a forecast of no known account, then of another
        assert figures(box, read, fc_of(rows, OLD + LATE, who))["usd_per_pct"] <= own, who
    bare = {k: v for k, v in read.items() if k != "account"}
    assert figures(box, bare, fc_of(rows, OLD + LATE, "old"))["usd_per_pct"] <= own


@pytest.mark.parametrize("on", ["", "busy"])
def test_an_idle_accounts_pace_never_lowers_another_reading(box, on):
    rows = [sess("s-b", "2026-11-05T05:00", 25, 100.0, "busy"), sess("s-i", "2026-11-04T05:00", 5, 20.0, "idle")]
    idle = [reading(f"2026-11-04T{h}:00:00Z", 14.0, NEW_RESET, "idle") for h in (11, 12, 13)]
    busy = [reading(f"2026-11-06T0{h}:00:00Z", 88.0 + h, NEW_RESET, "busy") for h in (2, 3, 4)]
    before = quota.forecast([{k: v for k, v in r.items() if k != "account"} for r in rows], idle + busy, NOW,
                            plans=PLANS)["pace"]["pct_h"]
    fc = fc_of(rows, idle + busy, "idle")
    assert fc["pace"]["pct_h"] == 0.0 < before
    q = figures(box, reading("2026-11-06T05:05:00Z", 93.0, NEW_RESET, on), fc)
    assert q["windows"]["week"]["pct"] > 95.0   # critical, as when every account counted
    assert wavegate.inputs(q)["pct_h"] >= before


def test_readings_with_no_account_still_bound_the_guard(box):
    """Too few readings of the account's own: the forecast is not known, the guard keeps the stricter figures."""
    bare = [reading(f"2026-11-06T0{h}:00:00Z", 80.0 + 2 * h, NEW_RESET) for h in (1, 2, 3, 4)]
    own = reading("2026-11-06T05:30:00Z", 90.0, NEW_RESET, "new")
    rows = [sess("s-x", "2026-11-05T01:00", 24, 30.0), sess("s-new", "2026-11-06T01:00", 5, 20.0, "new"),
            sess("s-old", "2026-11-04T01:00", 1, 2.0, "old")]
    fc = fc_of(rows, [*bare, own], "new")
    assert fc["conversion"] is None and fc["level"] == "unknown"
    q = figures(box, own, fc)
    assert q["usd_per_pct"] and wavegate.inputs(q)["pct_h"] > 0
    after = figures(box, NEW[0], fc_of(ROWS, OLD + NEW, "new"))   # another account's are never those of this one
    assert after["usd_per_pct"] is None and after["windows"]["week"]["pct"] == 23.0


def test_with_one_account_the_guards_figures_are_the_forecasts(box):
    fc = fc_of(ROWS[1:], LATE, "new")
    assert "guard" not in fc and "figures" not in figures(box, LATE[-1], fc)


# --- the accounts the machine names ---

@pytest.fixture
def two_seats(monkeypatch):
    monkeypatch.setattr(seat, "declared", lambda: [seat.Seat("box1", "claude-code", a) for a in ("new", "old")])


def bare_readings():
    return [{k: v for k, v in r.items() if k != "account"} for r in OLD]


def test_readings_from_before_the_seats_are_not_a_new_accounts(box, two_seats, monkeypatch):
    note(box, *bare_readings())
    monkeypatch.setattr(usage, "load", lambda: {"s": {k: v for k, v in ROWS[0].items() if k != "account"}})
    fc = quota.status_of([], None, NOW, quick=True)
    assert fc["conversion"] is None and fc["resets"] is None and fc["accounts"]["loose_readings"] == 4
    assert fc["accounts"]["loose_usd"] == 7200.0
    with pytest.raises(quota.QuotaError, match="no reset known"):
        quota.observe(23)


def test_an_unknown_session_names_the_accounts_the_seats_declare(box, two_seats, monkeypatch):
    monkeypatch.delenv("BRAIN_ACCOUNT")
    note(box, *OLD)
    monkeypatch.setattr(usage, "load", lambda: {r["session_id"]: r for r in ROWS})
    fc = quota.status_of([], None, NOW, quick=True)
    assert "account" not in fc and fc["accounts"] == {"unknown": ["new", "old"]}
    assert "this session's account is not known" in fc["line"]


def test_a_stale_dated_entry_never_sets_a_running_session_apart():
    stale = {"accounts": [{"alias": "old", "since": "2026-10-01"}]}
    rows = [ROWS[0], {k: v for k, v in ROWS[1].items() if k != "account"}]
    assert [r["account"] for r in quota.label(rows, OLD, NOW, "new", stale)] == ["old", ""]


def test_a_higher_reading_with_no_account_is_the_percent_now():
    fc = fc_of(ROWS, [*OLD, *LATE, reading("2026-11-06T05:40:00Z", 92.0, NEW_RESET)], "new")
    assert fc["pct_now"] >= 92.0 and fc["reading"]["pct"] == 92.0
    assert fc["conversion"]["n"] == 3 and "the latest is the percent now" in "\n".join(quota.render(fc))


def test_the_short_lines_say_whose_forecast_it_is():
    fc = fc_of(ROWS, OLD + LATE, "old")
    assert "for old only" in fc["line"] and "for old only" in lots.quota_answer(fc, NOW)[1]


def test_a_new_account_keeps_the_machines_median_session(project, box):
    led = _history(project)
    led.rows = [dict(row(f"d{i}", day="2026-11-05", usd=30.0), served=[], account="old") for i in range(2)] + [
        dict(row("l", day="2026-11-06", usd=4.0), end="2026-11-06T05:55:00Z", served=[], account="new")]
    note(box, *OLD, *NEW)
    live = quota.run(led, [project], NOW, plans=PLANS)["live"]
    assert live["median_session_usd"] == 30.0 and live["sessions"] == 1 and live["left_usd"] == 26.0


# --- the second review's cases ---

def bare(at, pct, resets=NEW_RESET, window="week"):
    return {**reading(at, pct, resets), "window": window}


def test_a_forecast_with_no_conversion_keeps_the_readings_time(box):
    """Its percent is the reading's: the pace runs from the reading, not from the forecast."""
    own = reading("2026-11-06T05:05:00Z", 94.0, NEW_RESET, "new")
    rows = [sess("s-x", "2026-11-05T01:00", 29, 30.0), sess("s-old", "2026-11-04T01:00", 1, 2.0, "old")]
    fc = fc_of(rows, [*(bare(f"2026-11-06T0{h}:00:00Z", 80.0 + 3 * h) for h in (1, 2, 3, 4)), own], "new")
    assert fc["conversion"] is None and fc["guard"]["near"]
    week = figures(box, own, {**fc, "now": "2026-11-06T05:55:00Z"})["windows"]["week"]
    assert week["at"] == "2026-11-06T05:05:00Z" and week["pct"] > 95.0


def test_unnamed_readings_of_the_weeks_before_still_bound_the_guard(box):
    own = reading("2026-11-06T05:30:00Z", 90.0, NEW_RESET, "new")
    before = [bare(f"2026-10-30T0{h}:00:00Z", 40.0 + h, "2026-11-02T12:00:00Z") for h in (1, 2, 3)]
    rows = [sess("s-x", "2026-10-28T01:00", 40, 30.0), sess("s-new", "2026-11-06T01:00", 5, 20.0, "new")]
    assert figures(box, own, fc_of(rows, [*before, *OLD[:1], own], "new"))["usd_per_pct"] > 0
    off = [{**r, "resets": "2026-11-03T12:00:00Z"} for r in before]   # another day of the week: another account's
    assert figures(box, own, fc_of(rows, [*off, *OLD[:1], own], "new"))["usd_per_pct"] is None


@pytest.mark.parametrize("who", ["new", "old"])
def test_a_5h_forecast_leaves_the_guard_the_weeks_figures(box, who):
    five = [{**reading(f"2026-11-06T0{h}:00:00Z", 10.0 * h, "2026-11-06T06:30:00Z", who), "window": "5h"}
            for h in (3, 4, 5)]
    week, five_h = fc_of(ROWS, [*OLD, *LATE, *five], who), fc_of(ROWS, [*OLD, *LATE, *five], who, window="5h")
    assert five_h["guard"]["strict"] == week["guard"]["strict"]
    q = figures(box, bare("2026-11-06T05:30:00Z", 70.0), five_h)
    assert q["figures"] == week["guard"]["strict"]
    mine = figures(box, reading("2026-11-06T05:30:00Z", 70.0, NEW_RESET, "new"), fc_of(
        ROWS, [*OLD, *LATE, *five], "new", window="5h"))
    assert mine["usd_per_pct"] == pytest.approx(50.0)   # the week's, never the 5-hour window's


def test_a_5h_pace_with_no_weekly_conversion_never_reads_lower(box):
    """No weekly conversion at all: the pooled rates of the 5-hour window bound the guard, as with one account."""
    five = [{**reading(f"2026-11-06T0{h}:00:00Z", 10.0 * h, "2026-11-06T06:30:00Z", "idle"), "window": "5h"}
            for h in (3, 4, 5)]
    rows = [sess("s-b", "2026-11-05T05:00", 25, 100.0, "busy"), sess("s-i", "2026-11-04T05:00", 5, 20.0, "idle")]
    q = figures(box, bare("2026-11-06T05:05:00Z", 93.0), fc_of(rows, five, "idle", window="5h"))
    assert q["windows"]["week"]["pct"] > 95.0 and wavegate.inputs(q)["pct_h"] is None


def test_an_unnamed_reading_is_the_percent_when_the_account_has_none_this_week():
    before = [reading(f"2026-11-02T0{h}:00:00Z", 10.0 * h, "2026-11-02T12:00:00Z", "new") for h in (6, 7, 8)]
    rows = [*ROWS, sess("s-n0", "2026-11-02T01:00", 8, 500.0, "new")]
    for own in (before, before[:1]):   # converted, then too few to convert
        fc = fc_of(rows, [*OLD, *own, bare("2026-11-06T05:30:00Z", 92.0)], "new")
        assert fc["pct_now"] >= 92.0 and fc["level"] != "room" and fc["estimated"] is False


def test_an_unnamed_5h_reading_is_not_dropped_in_silence():
    fc = fc_of(ROWS, [*OLD, *NEW, bare("2026-11-06T05:30:00Z", 95.0, "2026-11-06T08:00:00Z", "5h")], "new")
    assert fc["window_5h"]["read_pct"] == 95.0 and "the 5h window is about" in fc["advice"]
    assert "a reading with no account" in "\n".join(quota.render(fc))


# --- the merger's review ---

def test_a_reading_beside_much_unnamed_spending_is_not_converted(box):
    """$800 that name no account beside the account's $10: a rate over the $10 would refuse every start."""
    rows = [sess("s-x", "2026-11-05T01:00", 8, 100.0), sess("s-n", "2026-11-05T10:00", 1, 10.0, "new"),
            sess("s-o", "2026-10-20T01:00", 1, 5.0, "old")]
    own = [reading(f"2026-11-06T0{h}:00:00Z", 30.0 + (h - 2) / 6, NEW_RESET, "new") for h in (2, 3, 4, 5)]
    fc = fc_of(rows, own, "new")
    assert fc["conversion"] is None and fc["level"] == "unknown" and fc["uncalibrated"]["set_aside"] == 4
    assert "4 set aside" in fc["advice"]
    for read in (own[-1], {k: v for k, v in own[-1].items() if k != "account"}):   # near, then strict
        q = figures(box, read, fc)
        assert q["usd_per_pct"] == pytest.approx(27.0, abs=0.5) and q["windows"]["week"]["pct"] < 40
        s = {"caps": dict(governor.DEFAULTS), "quota": q, "kind": "agent", "now": "2026-11-06T06:00:00Z"}
        assert governor.verdict(s) is None


def test_a_5h_reading_beside_much_unnamed_spending_is_read_alone():
    rows = [*ROWS[1:], sess("s-x", "2026-11-06T04:00", 2, 100.0), ROWS[0]]
    five = {**reading("2026-11-06T05:00:00Z", 30.0, "2026-11-06T08:00:00Z", "new"), "window": "5h"}
    w5 = fc_of(rows, [*OLD, *NEW, five], "new")["window_5h"]
    assert w5["converted"] is False and w5["pct_now"] == 30.0


def test_an_account_that_spends_elsewhere_sets_no_strict_rate(box):
    rows = [ROWS[0], sess("s-n", "2026-11-05T10:00", 1, 6.0, "new")]
    away = [reading(f"2026-11-06T0{h}:00:00Z", 50.0, NEW_RESET, "new") for h in (3, 4, 5)]
    fc = fc_of(rows, [*OLD, *away], "old")
    assert fc["guard"]["strict"]["usd_per_pct"] > 10   # not $0.12 per %
    q = figures(box, away[-1], fc)
    assert q["strict"] is True
    said = governor.strict_hint(q)
    assert "brain usage quota --observe" in said and "session of this account" in said
    assert governor.strict_hint(figures(box, OLD[-1], fc)) == ""


def test_the_cap_refused_on_a_strict_rate_says_what_clears_it():
    s = {"caps": dict(governor.DEFAULTS), "quota_cap": 0, "brainstorm": False, "sessions": {"running": 1},
         "quota": {"strict": True, "windows": {"week": {"pct": 60.0}}}}
    _, check, why = next(governor._session_caps(s, s["caps"], s["quota"], "a new session"))
    assert check == "sessions" and "brain usage quota --observe" in why


def test_the_latest_unnamed_reading_counts_not_the_highest():
    own = [reading("2026-11-06T00:30:00Z", 5.0, NEW_RESET, "new")]
    fc = fc_of(ROWS, [*OLD, *own, bare("2026-11-06T01:00:00Z", 96.0), bare("2026-11-06T05:30:00Z", 9.0)], "new")
    assert fc["pct_now"] == 9.0
    low = fc_of(ROWS, [*OLD, *own, bare("2026-11-06T01:00:00Z", 96.0), bare("2026-11-06T05:30:00Z", 4.0)], "new")
    assert low["pct_now"] == 5.0


def test_a_percent_that_fell_in_one_window_is_said():
    fell = [reading("2026-11-06T04:00:00Z", 31.0, NEW_RESET, "new"), reading("2026-11-06T05:30:00Z", 9.0, NEW_RESET,
                                                                             "new")]
    fc = fc_of(ROWS, fell, "new")
    assert fc["fell"] == {"at": "2026-11-06T05:30:00Z", "pct": 9.0, "was_at": "2026-11-06T04:00:00Z", "was_pct": 31.0}
    assert "fell from 31 to 9 %" in fc["advice"] and "  fell      from 31 % (" in "\n".join(quota.render(fc))
    steady = fc_of(ROWS, [fell[1], reading("2026-11-06T05:40:00Z", 8.0, NEW_RESET, "new")], "new")
    assert "fell" not in steady   # a point less is a rounding
    assert "fell" not in fc_of(ROWS, [fell[0], {**fell[1], "account": "old"}], "")   # two names: two accounts


# --- one rule for every path: a rate drawn from too little spending never lowers a cap ---

def cap(q: dict) -> int | None:
    return governor.quota_cap(dict(governor.DEFAULTS), q, governor.DEFAULTS["session_hour_usd"])


def pooled_cap(rows, readings, read, window="week") -> int | None:
    """The cap of a machine that tells no account apart: every row and reading, no name."""
    fc = fc_of([{k: v for k, v in r.items() if k != "account"} for r in rows],
               [{k: v for k, v in r.items() if k != "account"} for r in readings], "", window=window)
    c = fc["conversion"]
    return cap({"usd_per_pct": c and c["usd_per_pct"], "windows": {"week": {"pct": read["pct"]}}})


@pytest.mark.parametrize("window", ["week", "5h"])
@pytest.mark.parametrize("who", ["new", "old", ""])        # own, then strict
@pytest.mark.parametrize("named", [True, False])           # its readings, or near's: ones that name none
@pytest.mark.parametrize("usd", [6.0, 40.0, 99.0])
def test_a_rate_from_too_little_spending_never_lowers_a_cap(box, usd, named, who, window):
    rows = [ROWS[0], sess("s-n", "2026-11-05T10:00", 1, usd, "new")]
    at = [reading(f"2026-11-06T0{h}:00:00Z", 50.0, NEW_RESET, "new" if named or h == 5 else "") for h in (2, 3, 4, 5)]
    five = [{**reading(f"2026-11-06T0{h}:00:00Z", 50.0, "2026-11-06T08:00:00Z", "new"), "window": "5h"}
            for h in (4, 5)]
    fc = fc_of(rows, [*OLD, *at, *five], who, window=window)
    q = figures(box, at[-1], fc)
    c = cap(q)
    assert c is None or c >= 8 or c >= pooled_cap(rows, [*OLD, *at, *five], at[-1], window), (c, q)
    assert c != 0 and q["windows"]["week"]["pct"] < 95.0
    if who == "new" and window == "week":
        assert fc["conversion"] is None and fc["level"] == "unknown"   # nor brain wave plan's « none »


def test_near_asks_the_same_spending(box):
    rows = [ROWS[0], sess("s-n", "2026-11-05T10:00", 1, 20.0, "new"), sess("s-x", "2026-11-05T11:00", 1, 9.0)]
    at = [reading(f"2026-11-06T0{h}:00:00Z", 10.0 * h, NEW_RESET, "new") for h in (3, 4, 5)]
    fc = fc_of(rows, [*OLD, *at], "new")
    assert fc["guard"]["near"] is None and cap(figures(box, at[-1], fc)) is None


def test_one_accounts_rate_never_brings_the_cap_to_0_alone(box):
    """$120 at 50 %: enough to convert, and a cap of 0 on that estimate alone; every account pooled gives more."""
    rows = [ROWS[0], sess("s-n", "2026-11-05T10:00", 1, 120.0, "new")]
    at = [reading(f"2026-11-06T0{h}:00:00Z", 50.0, NEW_RESET, "new") for h in (3, 4, 5)]
    for who in ("new", "old", ""):
        q = figures(box, at[-1], fc_of(rows, [*OLD, *at], who))
        assert q["usd_per_pct"] == pytest.approx(2.4) and cap(q) == 1, who
    full = reading("2026-11-06T05:30:00Z", 99.5, NEW_RESET, "new")   # no room however counted: 0, as with one account
    assert cap(figures(box, full, fc_of(rows, [*OLD, *at, full], "new"))) == 0
