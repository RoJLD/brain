"""Quota pacing (wi-brain-quota-pacing; spec-brain-cost §3.3; COST-3, 2026-11-02: the plan's quota from the
readings the sessions note, converted by the token ledger), at zero token.

The plan's quota is the real limit: a weekly window that resets at a fixed time (Monday 12:00 UTC on 2026-11-02) and,
at times, a 5-hour one. Only a model reads it, in the app (``get_usage``: each window's percent used and reset time).
A session that read it notes it with its time::

  brain usage quota --observe 28 --resets 2026-11-09T12:00Z [--window week|5h] [--at WHEN]

which appends the reading to ``<BRAIN_HOME>/usage/quota.jsonl`` (time, window, percent, reset, plan, host, and the
account it was read on when one is known: the session's seat, brain.seat, wi-brain-seat-identity; a log
rotated monthly, ``quota-YYYY-MM.jsonl`` kept 12 months, brain.stateio, and :func:`load_readings` reads them all);
without ``--resets`` a weekly reading takes the last reading's reset, moved by whole weeks past ``--at``. The token
ledger (brain.usage) has every session's cost at API prices by UTC hour; from them:

  conversion  each reading's percent over the ledger's cost since its window started (its reset minus the window's
              length): the percent of the window per dollar at API prices, the median of the readings of the last
              ``FACTOR_DAYS`` days (each with ``MIN_USD`` of cost at least); 100 / it: the window at API prices.
              Only the readings of the plan in force count (a reading's own ``plan``, else the plan of its day in
              config.json ``usage.plans``): a plan's quota in dollars is its own, so a median across an Ultra and
              a Pro week would be neither. Until the plan has ``CAL_MIN`` converted readings the conversion is
              uncalibrated and the weekly window is not converted; the 5-hour window's latest reading, with the
              ledger's cost since, gives an estimate of that window instead.
  now         the latest reading of the window in force plus the ledger's cost since, converted; without one, the
              cost since the window started, converted (an estimate, said so).
  pace        the cost of the last ``PACE_HOURS`` hours per hour, converted: the percent at the reset if it goes on,
              and the time it reaches 100 % when that comes first.
  session-h   what a session-hour cost over the last ``SESSION_HOUR_DAYS`` days: the sessions' hourly buckets (each
              with its subagents' and workflow agents' cost) over their count. Information by default: the usage
              governor's cap reads it only with config.json ``usage.guard.session_hour_measured`` true, and then when
              it is above ``usage.guard.session_hour_usd``, so an ultracode wave's cost counts.
  live        the sessions whose ledger row moved in the last ``LIVE_MIN`` minutes, their cost of the last hour, and
              what their items have left: each item's recorded estimate (props.cost_estimate), else the estimate of
              the most alike finished items times the class's calibration (brain.cost), minus its cost so far; a
              session that serves no item: the median session's cost minus its own.
  queue       the startable P0/P1 items no live session serves, in priority order, each at its estimate: how many
              fit in the room the live sessions leave.
  advice      under the quota stop at the reset: room for waves (and how many queue items fit); from the stop to
              100 %: open only P0/P1 waves; 100 % before the reset, at the pace or with the live sessions' left, or
              the week's percent now at a stop the run mode in force sets: open no new wave, finish the live ones.
              The stop is the run mode in force's (config.json ``run_modes``, brain.runmodes; default ``WARN``, 85,
              the standing ADR's, which only moves the P0/P1 line).

One account (wi-brain-quota-pools, its first slice): the forecast, its conversion and its pace read one account's
readings and sessions, the one :func:`reading_account` gives the session that computes it. A session's account is the
one its snapshot captured, else config.json ``usage.accounts``' entry since a day (:func:`label`), never the default
seat, which moves with the account in use. While only one account is named, everything is read as its own. With several:

  another's   its readings and sessions are left out, their cost said; an account with too few readings says so.
  no account  a session that names none counts in the percent and the pace, never in the conversion (it would lower the
              percent per dollar): the spending is never hidden, and its cost is said. A reading whose window holds
              more than ``LOOSE_SHARE`` of it beside the account's own cost is not converted either: a rate over the
              account's dollars alone would inflate every dollar it is then applied to. Nor is one with less than
              ``GUARD_MIN_USD`` of its own: a rate drawn from too little spending never lowers a cap. A reading that
              names none is said and not converted; in the account's own window, the latest one is the percent now when it is
              higher.
  not known   the session's own account: every reading and every session count, as with one account, and it is said.

One name whose readings give two resets while a window still ran, or whose percent fell inside one, is said too: two
accounts under one name (a seat that keeps no login, brain.seat), or a window that moved or was given back. The
forecast keeps its ``account`` and, with several, the ``guard``'s own figures (:func:`_guard_figures`): the usage
governor's thresholds never loosen through an account it cannot tell.

``brain usage quota`` prints it, ``brain status`` gives its line, and each computation writes
``<BRAIN_HOME>/usage/quota.json`` (the forecast and its line): the cockpit's to read, as its panels re-read a file
that changed.

Known limits: the ledger is this machine's, while sessions on another machine spend the same quota: the conversion
overstates the percent per dollar while they run. The per-model weekly windows (Fable) are not converted: the hourly
buckets are not split by model. A session that ran on two accounts counts whole for the last one it captured.
"""

from __future__ import annotations

import json
import os
import re
import socket
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, cost, paths, projects, provenance, resume, stateio, timing, usage

WINDOWS = {"week": timedelta(days=7), "5h": timedelta(hours=5)}
FACTOR_DAYS = 28
MIN_USD = 5.0  # a reading over less cost since its window started gives no conversion
CAL_MIN = 3  # converted readings of the plan in force before its conversion counts as calibrated
PACE_HOURS = 24
LOOSE_SHARE = 0.1  # with several accounts: the spending that names none, over the account's own, a conversion stands
GUARD_MIN_USD = 100.0  # with several accounts: the cost in a reading's window before one account's rate is drawn
FELL = 2.0  # points a percent loses inside one window before it is said (a point is a rounding)
LIVE_MIN = 15
SKEW = timedelta(minutes=5)  # a reading this far after now is a clock's skew, not the future; two resets this close
# are the same (get_usage gives 2026-11-09T12:00:00.433Z, then 11:59:59.654Z)
WARN = 85.0   # the quota stop when config.json run_modes sets none (brain.runmodes.QUOTA_STOP)
SESSION_HOUR_DAYS = 7
SESSION_HOUR_MIN = 4  # session-hours before the measure is given
SESSION_HOUR_MIN_USD = 0.5  # a session's hour under this (a resume, a last message) is not a session-hour
LEVELS = ("unknown", "room", "p0p1", "none")
_Z_RE = re.compile(r"Z$", re.I)


class QuotaError(ValueError):
    pass


def readings_file() -> Path:
    return paths.brain_home() / "usage" / "quota.jsonl"


def status_file() -> Path:
    return paths.brain_home() / "usage" / "quota.json"


def parse_time(text: str | None, now: datetime) -> datetime:
    """An ISO 8601 time (``2026-11-09T12:00Z``, ``2026-11-09T12:00:00.433Z``, ``2026-11-02 21:05``; UTC when it names
    no zone) or ``now``."""
    t = (text or "").strip()
    if not t or t.lower() == "now":
        return now
    try:
        dt = datetime.fromisoformat(_Z_RE.sub("+00:00", t.replace(" ", "T", 1)))
    except ValueError:
        raise QuotaError(f"{text!r}: an ISO time (2026-11-09T12:00Z) or now") from None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def _dt(text: str | None) -> datetime | None:
    try:
        return parse_time(text, datetime.now(timezone.utc)) if text else None
    except QuotaError:
        return None


def when(dt: datetime | None) -> str:
    """``Mon 2026-11-09 12:00 UTC``."""
    return dt.astimezone(timezone.utc).strftime("%a %Y-%m-%d %H:%M UTC") if dt else "-"


# --- readings ---

def load_readings() -> list[dict]:
    """The readings noted on this machine, oldest first, from the live file and its monthly files
    (brain.stateio.log_files); a line that is not a reading is skipped, a file that cannot be read too."""
    out, lines = [], []
    for f in stateio.log_files(readings_file()):
        try:
            lines += f.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("window") in WINDOWS and _dt(r.get("at")) and isinstance(
                r.get("pct"), (int, float)):
            out.append(r)
    return sorted(out, key=lambda r: r["at"])


def infer_resets(readings: list[dict], window: str, at: datetime) -> datetime | None:
    """The reset in force at ``at``: the last reading's, moved by whole windows past ``at`` (a weekly window resets at
    a fixed time; a 5-hour one starts with its first message, so it is never inferred)."""
    if window != "week":
        return None
    last = next((_dt(r.get("resets")) for r in reversed(readings) if r["window"] == window and r.get("resets")), None)
    if last is None:
        return None
    step = WINDOWS[window]
    while last <= at:
        last += step
    while last - step > at:
        last -= step
    return last


def reading_account(day: str, env=None, cfg_usage=None) -> str:
    """The account a reading is taken on (get_usage reads the session's own account): brain.provenance's order with
    the shell's environment (``BRAIN_ACCOUNT``, the seat ``BRAIN_SEAT`` picks, the one that keeps the Claude account
    the session runs on, this machine's default seat, then
    config.json ``usage.accounts`` on ``day``); '' when none is known."""
    if cfg_usage is None:
        cfg_usage = config.load().data.get("usage")
    return provenance.resolve("", day, cfg_usage, env=os.environ if env is None else env).get("account", "")


def observe(pct: float, window: str = "week", at: datetime | None = None, resets: datetime | None = None,
            plans=None, account: str | None = None) -> dict:
    """Append a reading of the plan's quota (``get_usage``'s percent used of ``window``, read at ``at``) and return
    it; with its ``account`` (wi-brain-seat-identity: :func:`reading_account` when None, '' for none) when one is
    known."""
    now = usage.now_utc()
    at = at or now
    if window not in WINDOWS:
        raise QuotaError(f"{window!r}: one of {', '.join(WINDOWS)}")
    if not 0 <= pct <= 100:
        raise QuotaError(f"{pct}: a percent between 0 and 100")
    if at > now + SKEW:
        raise QuotaError(f"{iso(at)}: a reading in the future")
    acct = account if account is not None else reading_account(iso(at)[:10])
    if resets is None:
        noted = load_readings()
        named = named_accounts(noted, config.load().data.get("usage"))
        resets = infer_resets(of_account(noted, acct, named), window, at)
    if resets is not None:
        resets = (resets + timedelta(seconds=30)).replace(second=0, microsecond=0)  # to the nearest minute
    if resets is None:
        raise QuotaError(f"no reset known for the {window} window: give --resets (get_usage's resetsAt)")
    if not at < resets <= at + WINDOWS[window]:
        raise QuotaError(f"{iso(resets)}: the {window} window in force at {iso(at)} resets after it and within "
                         f"{WINDOWS[window]}")
    rec = {"v": 1, "at": iso(at), "window": window, "pct": float(pct), "resets": iso(resets),
           "plan": usage.plan_of(iso(at)[:10], plans), "host": socket.gethostname()}
    if acct:
        rec["account"] = acct
    f = readings_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    stateio.rotate_log(f, now, keep=stateio.LOG_RETENTION["quota"])
    timing.append(f, rec)
    return rec


# --- the accounts ---

def account_of(r: dict) -> str:
    """The account a reading or a labelled row names, '' for none (or for what is not an alias)."""
    return provenance.safe_alias(r.get("account"))


def _config_accounts(cfg_usage) -> list[dict]:
    return [a for a in provenance.accounts(cfg_usage) if a["harness"] in ("", provenance.HARNESS)]


def named_accounts(readings: list[dict], cfg_usage=None) -> set[str]:
    """The accounts this machine names: its readings', its Claude Code seats', config.json ``usage.accounts``'."""
    from . import seat

    return ({account_of(r) for r in readings} | {a["alias"] for a in _config_accounts(cfg_usage)}
            | {s.account for s in seat.declared() if s.harness == provenance.HARNESS}) - {""}


def of_account(readings: list[dict], account: str, named: set[str]) -> list[dict]:
    """The readings of ``account``: every one when it is not known or when ``named`` holds no other."""
    if not account or not named - {account}:
        return readings
    return [r for r in readings if account_of(r) == account]


def label(rows: list[dict], readings: list[dict], now: datetime, account: str, cfg_usage=None) -> list[dict]:
    """``rows`` (copies) with the account each ran on: its own, what its session captured, else the entry of config.json
    ``usage.accounts`` since a day, unless today's entry is not ``account`` (the owner's dates are behind: a session
    with no snapshot yet would pass for another's); none is guessed from the default seat. Only when the machine names
    several accounts (:func:`named_accounts`), and only for the rows a conversion can reach (a snapshot is a file per
    session); else ``rows`` as they are."""
    if len(named_accounts(readings, cfg_usage) | ({account} - {""})) < 2:
        return rows
    dated = [a for a in _config_accounts(cfg_usage) if a["since"]]
    if account and provenance.account_on(iso(now)[:10], dated).get("alias") != account:
        dated = []
    lo = now - timedelta(days=FACTOR_DAYS) - WINDOWS["week"]
    out = []
    for r in rows:
        own = account_of(r)
        if not own and (_dt(r.get("end")) or now) >= lo:
            own = provenance.captured(str(r.get("session_id") or "")).get("account") or provenance.account_on(
                str(r.get("start") or "")[:10], dated).get("alias", "")
        out.append({**r, "account": own})
    return out


def _shares(rows: list[dict], readings: list[dict], account: str,
            named=()) -> tuple[list[dict], list[dict], list[dict], bool]:
    """(the rows that count, those the conversion reads, the readings used, whether an account was set apart: one the
    rows, the readings or ``named`` name)."""
    others = {account_of(r) for r in [*rows, *readings]} | set(named)
    others -= {account, ""}
    if not account or not others:
        return rows, rows, readings, False
    return ([r for r in rows if account_of(r) in (account, "")], [r for r in rows if account_of(r) == account],
            [r for r in readings if account_of(r) == account], True)


def _set_apart(rows: list[dict], readings: list[dict], account: str, start: datetime, now: datetime) -> dict:
    """What the forecast of ``account`` left out or could not attribute, for :func:`render`: the others' cost since
    ``start`` and readings, and those that name no account."""
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(account_of(r), []).append(r)
    noted = [account_of(r) for r in readings]
    names = sorted({*by, *noted} - {account, ""})
    return {"since": iso(start), "others": {a: round(usage.cost_between(by.get(a, []), start, now), 2) for a in names},
            "others_readings": {a: noted.count(a) for a in names},
            "loose_usd": round(usage.cost_between(by.get("", []), start, now), 2), "loose_readings": noted.count("")}


def two_windows(readings: list[dict], window: str) -> dict | None:
    """{at, resets, was_at, was_resets}: the first reading of the weekly window in force when an earlier reading gave
    another reset, not reached yet; None otherwise, or when the two name two accounts. One account's window resets at
    one time, so they are two accounts under one name, or the window moved."""
    rs = [(_dt(r["at"]), _dt(r.get("resets")), account_of(r)) for r in readings if r["window"] == window == "week"]
    rs = [x for x in rs if x[0] and x[1]]
    was = next((x for x in reversed(rs) if abs(x[1] - rs[-1][1]) > SKEW), None)
    if was is None or len({was[2], rs[-1][2]} - {""}) > 1:
        return None
    at, resets, _ = next(x for x in rs[rs.index(was) + 1:] if abs(x[1] - rs[-1][1]) <= SKEW)
    if at >= was[1]:   # the earlier window had ended: the next one, as usual
        return None
    return {"at": iso(at), "resets": iso(resets), "was_at": iso(was[0]), "was_resets": iso(was[1])}


def fell(readings: list[dict], resets: datetime | None) -> dict | None:
    """{at, pct, was_at, was_pct}: the last time a weekly percent lost more than ``FELL`` points between two readings of
    one name in the window that ends at ``resets``; None when it never did. A window only fills up, so they are two
    accounts under one name, or the provider gave some of it back."""
    last: dict[str, dict] = {}
    out = None
    for r in readings:
        at = _dt(r.get("resets"))
        if r["window"] != "week" or resets is None or at is None or abs(at - resets) > SKEW:
            continue
        was = last.get(account_of(r))
        if was and r["pct"] < was["pct"] - FELL:
            out = {"at": r["at"], "pct": r["pct"], "was_at": was["at"], "was_pct": was["pct"]}
        last[account_of(r)] = r
    return out


def _attributed(rows: list[dict], own: list[dict], start: datetime, end: datetime, least: float = 0.0) -> bool:
    """Whether [start, end) can give the rate of the account whose rows are ``own``, ``rows`` holding those that name no
    account too: these at most ``LOOSE_SHARE`` of its own cost, itself ``least`` dollars at least."""
    if rows is own and not least:
        return True
    mine = usage.cost_between(own, start, end)
    return mine >= least and usage.cost_between(rows, start, end) - mine <= LOOSE_SHARE * mine


def _convertible(readings: list[dict], rows: list[dict], own: list[dict], window: str, now: datetime,
                 least: float = 0.0) -> list[dict]:
    """The readings of ``window`` in the last ``FACTOR_DAYS`` that a conversion over ``own`` can use
    (:func:`_attributed`)."""
    out = []
    for r in readings:
        at, resets = _dt(r.get("at")), _dt(r.get("resets"))
        if r["window"] == window and at and resets and at >= now - timedelta(days=FACTOR_DAYS) and _attributed(
                rows, own, resets - WINDOWS[window], at, least):
            out.append(r)
    return out


# --- conversion ---

def plan_of_reading(r: dict, plans=None) -> str:
    """The plan a reading was taken under: its own ``plan``, else the plan of its day in ``plans``."""
    return str(r.get("plan") or "") or usage.plan_of(str(r.get("at") or "")[:10], plans)


def calibrate(rows: list[dict], readings: list[dict], window: str, now: datetime, plan: str | None = None,
              plans=None) -> dict | None:
    """{pct_per_usd, usd_per_pct, quota_usd, n, plan, readings: [...]}: the readings of ``plan`` (every plan when
    None) in the last ``FACTOR_DAYS`` days with ``MIN_USD`` of cost since their window started, each its percent
    over that cost, and their median; None without one. Whether ``n`` is enough is the caller's (``CAL_MIN``)."""
    out = []
    for r in readings:
        at, resets = _dt(r.get("at")), _dt(r.get("resets"))
        if r["window"] != window or not at or not resets or at < now - timedelta(days=FACTOR_DAYS):
            continue
        if plan and plan_of_reading(r, plans) != plan:
            continue
        spent = usage.cost_between(rows, resets - WINDOWS[window], at)
        if spent >= MIN_USD and r["pct"] > 0:
            out.append({**r, "usd": round(spent, 2), "pct_per_usd": r["pct"] / spent})
    if not out:
        return None
    f = statistics.median(x["pct_per_usd"] for x in out)
    return {"pct_per_usd": f, "usd_per_pct": 1 / f, "quota_usd": 100 / f, "n": len(out), "plan": plan or "",
            "readings": out}


def _rates(own: list[dict], counted: list[dict], readings: list[dict], now: datetime, plan: str, plans,
           window: str = "week", least: float = 0.0) -> dict | None:
    """{usd_per_pct, pct_h} of the week (or ``window``): the conversion of ``readings`` over ``own`` and the pace of
    ``counted``; None under ``CAL_MIN`` converted readings (:func:`_convertible`, ``least`` dollars of own cost)."""
    cal = calibrate(own, _convertible(readings, counted, own, window, now, least), window, now, plan, plans)
    if cal is None or cal["n"] < CAL_MIN:
        return None
    usd = usage.cost_between(counted, now - timedelta(hours=PACE_HOURS), now)
    return {"usd_per_pct": round(cal["usd_per_pct"], 6), "pct_h": round(usd / PACE_HOURS * cal["pct_per_usd"], 3)}


def _same_phase(r: dict, resets: datetime) -> bool:
    """Whether the weekly reading ``r`` resets a whole number of weeks from ``resets``: one account's windows do."""
    at = _dt(r.get("resets"))
    if at is None:
        return False
    off = (at - resets) % WINDOWS["week"]
    return min(off, WINDOWS["week"] - off) <= SKEW


def _guard_figures(rows: list[dict], readings: list[dict], account: str, now: datetime, plan: str, plans,
                   window: str) -> dict:
    """What the usage governor reads when the machine names several accounts (brain.governor): ``strict``, the lowest $
    per % and the highest pace among every account pooled (the figures of a machine that tells none apart) and each
    account alone, for a reading that is not the forecast's; ``near``, for the forecast's own account when it has
    too few readings, those that name none and reset with it (this week's or one before) counted with them. Always the
    week's, whatever the forecast's ``window``: when no week converts, ``strict`` falls back to the pooled rates of that
    window, which a machine that tells no account apart would read. None each when nothing converts, and no rate but
    the week's pooled one is drawn from less than ``GUARD_MIN_USD`` in a reading's window (an account that spends mostly
    on another machine, a new one). ``pooled``: the $ per % of every account pooled, under which no cap falls to 0."""
    weekly = [r for r in readings if r["window"] == "week"]
    resets = infer_resets([r for r in weekly if account_of(r) == account], "week", now) if account else None

    def of(*who: str) -> list[dict]:
        return [r for r in rows if account_of(r) in who]

    pooled = _rates(rows, rows, weekly, now, plan, plans)
    every = [pooled] + [
        _rates(of(a), of(a, ""), [r for r in weekly if account_of(r) == a], now, plan, plans, least=GUARD_MIN_USD)
        for a in sorted({account_of(r) for r in weekly} - {""})]
    if not any(every):
        pooled = _rates(rows, rows, readings, now, plan, plans, window, least=GUARD_MIN_USD)
        every = [pooled]
    known = [x for x in every if x]
    near = [r for r in weekly if account_of(r) in (account, "") and _same_phase(r, resets)] if resets else []
    mine = of(account, "")
    return {"strict": {"usd_per_pct": min(x["usd_per_pct"] for x in known), "pct_h": max(x["pct_h"] for x in known)}
            if known else None, "near": _rates(mine, mine, near, now, plan, plans, least=GUARD_MIN_USD),
            "pooled": pooled and pooled["usd_per_pct"]}


def estimate_5h(rows: list[dict], readings: list[dict], now: datetime, plan: str | None = None,
                plans=None, own: list[dict] | None = None) -> dict | None:
    """The 5-hour window in force estimated from its latest reading of ``plan``: the reading's percent plus the
    ledger's cost since, at the percent per dollar that reading itself gave (its percent over the cost since the
    window started, of the rows ``own`` when given: its account's; without ``MIN_USD`` of it, or beside too much that
    names no account, :func:`_attributed`, the reading alone).
    None without a reading in force."""
    span = WINDOWS["5h"]
    best = None
    for r in readings:
        at, resets = _dt(r.get("at")), _dt(r.get("resets"))
        if r["window"] != "5h" or not at or not resets or not now < resets <= now + span + SKEW or at > now + SKEW:
            continue
        if plan and plan_of_reading(r, plans) != plan:
            continue
        if best is None or r["at"] > best[0]["at"]:
            best = (r, at, resets)
    if best is None:
        return None
    r, at, resets = best
    spent = usage.cost_between(rows if own is None else own, resets - span, at)
    since = usage.cost_between(rows, min(at, now), now)
    clean = own is None or _attributed(rows, own, resets - span, at)
    f = r["pct"] / spent if spent >= MIN_USD and r["pct"] > 0 and clean else None
    return {"pct_now": round(min(100.0, r["pct"] + (since * f if f else 0.0)), 1), "read_pct": r["pct"],
            "at": r["at"], "resets": iso(resets), "since_usd": round(since, 2), "converted": f is not None}


# --- the estimates of items ---

def estimator(led: cost.Ledger):
    """item id -> (usd, basis) or None: its recorded estimate, else the most alike finished items' median times the
    class's calibration (brain.cost)."""
    pool = cost.history(led)
    cal = cost.calibration(cost.backtests(led))

    def est(item_id: str):
        it = led.items.get(item_id)
        if it is None:
            return None
        rec = cost.parse_estimate(str(it.props.get("cost_estimate") or "")).get("usd")
        if rec:
            return rec, "recorded"
        target = cost.target_of(led, item_id)
        raw = cost.raw_estimate([a for a in pool if a["id"] != item_id], target)
        if not raw["cost"]:
            return None
        c = cal.get(target["class"]) or cal.get("*") or {"factor": 1.0}
        return raw["cost"]["median"] * c["factor"], "similar"

    return est


def live_of(led: cost.Ledger, now: datetime, est, rows: list[dict] | None = None) -> dict:
    """The live sessions (a row that moved in the last ``LIVE_MIN`` minutes) of ``rows`` (the ledger's when None),
    their cost of the last hour and what their items have left."""
    rows = led.rows if rows is None else rows

    def is_live(r: dict) -> bool:
        return (_dt(r.get("end")) or now - timedelta(days=1)) >= now - timedelta(minutes=LIVE_MIN)

    live = [r for r in rows if is_live(r)]
    # a session's typical cost is a price in dollars: the whole ledger's, whichever account paid
    week = [r.get("cost") or 0.0 for r in led.rows if not is_live(r) and usage.in_window(
        r, str((now - timedelta(days=7)).date()), "")]
    median = statistics.median(week) if week else 0.0
    left, items = 0.0, []
    for r in live:
        served = [i for i in r.get("served") or [] if i in led.items]
        known = [(i, est(i)) for i in served]
        known = [(i, e) for i, e in known if e]
        if known:
            for i, (usd, _basis) in known:
                if i not in items:
                    items.append(i)
                    left += max(0.0, usd - cost.actual(led.items[i])["cost"])
        else:
            left += max(0.0, median - (r.get("cost") or 0.0))
    return {"sessions": len(live), "items": items, "last_hour_usd": round(usage.cost_between(
        rows, now - timedelta(hours=1), now), 2), "left_usd": round(left, 2), "median_session_usd": round(median, 2)}


def queue_of(led: cost.Ledger, projs: list[projects.Project], skip: list[str], est) -> list[dict]:
    """The startable P0/P1 items (brain.status's frontier) not in ``skip``, P0 first, each with its estimate."""
    from .status import _store, frontier  # brain.status imports this module

    out = []
    for p in projs:
        if not p.root.is_dir():
            continue
        for n in frontier(_store(p)):
            pr = resume._priority(n)
            if pr not in resume.PRIORITIES or n["id"] in skip:
                continue
            e = est(n["id"])
            out.append({"id": n["id"], "project": p.name, "priority": pr, "usd": round(e[0], 2) if e else None,
                        "basis": e[1] if e else ""})
    return sorted(out, key=lambda q: (q["priority"], q["project"], q["id"]))


# --- the session-hour ---

def session_hour(rows: list[dict], now: datetime, days: int = SESSION_HOUR_DAYS) -> dict | None:
    """What a session-hour cost at API prices over the last ``days`` days (wi-brain-usage-workflow-agents): the cost
    of the sessions' hourly buckets over their count, a bucket being one session's UTC hour with
    ``SESSION_HOUR_MIN_USD`` of cost at least. A session's hours hold its subagents' and workflow agents' cost (brain.usage merges them), so an
    hour that ran a workflow costs its agents too. None below ``SESSION_HOUR_MIN`` buckets. The governor reads it
    (``quota.json``) only with config.json ``usage.guard.session_hour_measured`` true, and then when it is above
    ``usage.guard.session_hour_usd``."""
    lo = now - timedelta(days=days)
    usd, n = 0.0, 0
    for r in rows:
        for key, b in (r.get("hours") or {}).items():
            c = b.get("cost") or 0.0
            try:
                at = datetime.fromisoformat(key + ":00:00").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if lo <= at < now and c >= SESSION_HOUR_MIN_USD:
                usd += c
                n += 1
    if n < SESSION_HOUR_MIN:
        return None
    return {"usd": round(usd / n, 2), "hours": n, "total_usd": round(usd, 2), "days": days}


# --- the forecast ---

def forecast(rows: list[dict], readings: list[dict], now: datetime, window: str = "week", live: dict | None = None,
             queue: list[dict] | None = None, plans=None, stop: dict | None = None, account: str = "",
             named=()) -> dict:
    """The window's percent now, at the reset at the last ``PACE_HOURS`` hours' pace, the live sessions' and the
    queue's share, and the advice (``LEVELS``). Only the readings of the plan in force (``plans``: config.json
    ``usage.plans``) are used; below ``CAL_MIN`` converted ones the conversion is uncalibrated (``uncalibrated``)
    and a weekly forecast gives the 5-hour window's estimate (``window_5h``) instead. ``stop``: {pct, mode, set},
    the quota stop (default :func:`quota_stop`'s). ``account``: the one it is for ('' when not known): when the
    ``rows`` (:func:`label`), the readings or ``named`` (:func:`named_accounts`) name another, only its own count, and
    what names none (the module's docstring)."""
    plan = usage.plan_of(iso(now)[:10], plans)
    all_rows, everyone = rows, readings
    noted = [r for r in readings if r["window"] == window]
    rows, own, readings, apart = _shares(rows, readings, account, named)
    every = readings  # the account's: so is the weekly reset, whatever the plan; only the conversion is the plan's
    readings = [r for r in readings if not plan or plan_of_reading(r, plans) == plan]
    fc: dict = {"window": window, "now": iso(now), "plan": plan, "readings": len(
        [r for r in readings if r["window"] == window])}
    if account:
        fc["account"] = account
    since = now - timedelta(days=FACTOR_DAYS)
    recent = [r for r in readings if r["window"] == window and (_dt(r["at"]) or now) >= since]
    least = GUARD_MIN_USD if window == "week" else 0.0   # a 5-hour window holds less, and bounds no cap
    clean = _convertible(recent, rows, own, window, now, least) if apart else recent
    cal = calibrate(own, clean, window, now, plan, plans)
    n_cal = cal["n"] if cal else 0
    if n_cal < CAL_MIN:
        cal = None
    fc["uncalibrated"] = None if cal else {"plan": plan, "n": n_cal, "needed": CAL_MIN} | (
        {"account": account} if apart else {}) | ({"set_aside": len(recent) - len(clean)} if recent != clean else {})
    if fc["uncalibrated"] and window == "week":
        w5 = estimate_5h(rows, readings, now, plan, plans, own)
        bare = estimate_5h(rows, [r for r in everyone if apart and not account_of(r)], now, plan, plans)
        fc["window_5h"] = dict(bare, no_account=True) if bare and (not w5 or bare["pct_now"] > w5["pct_now"]) else w5
    fc["conversion"] = cal and {k: (round(v, 6) if isinstance(v, float) else v) for k, v in cal.items()
                                if k != "readings"} | {"readings": [
                                    {k: r[k] for k in ("at", "pct", "resets", "usd", "host") if k in r}
                                    | {"pct_per_usd": round(r["pct_per_usd"], 6)} for r in cal["readings"]]}
    f = cal["pct_per_usd"] if cal else None
    resets = infer_resets(every, window, now) if window == "week" else next(
        (_dt(r["resets"]) for r in reversed(every) if r["window"] == window and (_dt(r.get("resets")) or now) > now),
        None)
    current = [r for r in readings if r["window"] == window and resets
               and abs((_dt(r.get("resets")) or now) - resets) <= SKEW
               and (_dt(r["at"]) or now) <= now + SKEW]
    fc["resets"], fc["hours_left"] = iso(resets), round((resets - now).total_seconds() / 3600, 1) if resets else None
    names = sorted(({account_of(r) for r in [*all_rows, *noted]} | set(named)) - {""})
    if apart:
        fc["accounts"] = _set_apart(all_rows, noted, account, (resets or now) - WINDOWS[window], now)
    elif not account and len(names) > 1:
        fc["accounts"] = {"unknown": names}
    if "accounts" in fc:
        fc["guard"] = _guard_figures(all_rows, everyone, account, now, plan, plans, window)
    moved = two_windows(every, window)
    if moved:
        fc["two_windows"] = moved
    less = fell(every, resets) if window == "week" else None
    if less:
        fc["fell"] = less
    pct = None
    if current:
        r = max(current, key=lambda x: x["at"])
        since = usage.cost_between(rows, min(_dt(r["at"]), now), now)
        pct = r["pct"] + (since * f if f else 0.0)
        fc["reading"] = {"at": r["at"], "pct": r["pct"], "since_usd": round(since, 2)}
        fc["estimated"] = False
    elif resets and f:
        spent = usage.cost_between(rows, resets - WINDOWS[window], now)
        pct = spent * f
        fc["reading"] = None
        fc["estimated"] = True
    # the latest reading of this window, when it names no account and says more than the account's own: never hidden
    loose = [r for r in noted if not account_of(r) and _dt(r["at"]) <= now + SKEW
             and r["at"] > ((fc.get("reading") or {}).get("at") or "")
             and _dt(r.get("resets")) and abs(_dt(r["resets"]) - resets) <= SKEW] if apart and resets else []
    r = max(loose, key=lambda x: x["at"], default=None)
    if r and r["pct"] > (pct or 0.0):
        since = usage.cost_between(rows, min(_dt(r["at"]), now), now)
        pct = r["pct"] + (since * f if f else 0.0)
        fc["reading"] = {"at": r["at"], "pct": r["pct"], "since_usd": round(since, 2)}
        fc["estimated"], fc["accounts"]["loose_used"] = False, True
    fc["pct_now"] = round(pct, 1) if pct is not None else None
    if f:
        usd = usage.cost_between(rows, now - timedelta(hours=PACE_HOURS), now)
        pace = {"hours": PACE_HOURS, "usd": round(usd, 2), "usd_h": round(usd / PACE_HOURS, 2),
                "pct_h": round(usd / PACE_HOURS * f, 3)}
        if pct is not None and resets:
            at_reset = pct + pace["pct_h"] * (resets - now).total_seconds() / 3600
            pace["at_reset"] = round(at_reset, 1)
            if at_reset >= 100 and pace["pct_h"] > 0:
                full = now + timedelta(hours=max(0.0, 100 - pct) / pace["pct_h"])
                pace["full_at"] = iso(full) if full < resets else None
        fc["pace"] = pace
    fc["session_hour"] = session_hour(all_rows, now)   # a price in dollars, whichever account pays it
    if live is not None:
        fc["live"] = dict(live, left_pct=round(live["left_usd"] * f, 1) if f else None)
    if queue is not None:
        q = {"items": len(queue), "usd": round(sum(x["usd"] or 0 for x in queue), 2), "fit": 0, "fit_usd": 0.0,
             "first": [x["id"] for x in queue[:5]]}
        if f and pct is not None:
            room = 100 - pct - ((live or {}).get("left_usd") or 0) * f
            q["room_pct"] = round(room, 1)
            used = 0.0
            for x in queue:
                if x["usd"] is None or used + x["usd"] * f > room:
                    break
                used += x["usd"] * f
                q["fit"] += 1
                q["fit_usd"] += x["usd"]
            q["fit_usd"] = round(q["fit_usd"], 2)
        fc["queue"] = q
    # the mode's stop is a weekly percent: the other windows keep the default line and no stop now
    fc["quota_stop"] = (stop or quota_stop()) if window == "week" else {"pct": WARN, "mode": "", "set": False}
    fc["level"], fc["advice"] = advice(fc)
    fc["line"] = line(fc)
    return fc


def quota_stop(root: Path | None = None) -> dict:
    """{pct, mode, set}: the quota stop of the run mode in force (config.json ``run_modes``, brain.runmodes; ``set``:
    a key gave it, not the default); :data:`WARN` when config.json cannot be read."""
    from . import runmodes
    try:
        cfg = config.load(root)
        m = runmodes.mode(cfg)
        return {"pct": m["quota_stop"], "mode": m["name"], "set": m["sources"]["quota_stop"] != "default"}
    except (OSError, ValueError, TypeError, KeyError, OverflowError):   # an odd config.json never breaks the quota
        return {"pct": WARN, "mode": runmodes.CURRENT, "set": False}


def advice(fc: dict) -> tuple[str, str]:
    """(level, words) of the forecast; the words say whose it is when the machine names several accounts, and when it
    may mix two under one name (the level stays)."""
    level, words = _advice(fc)
    accounts = fc.get("accounts") or {}
    if accounts.get("unknown"):
        words += "; every account counted, this session's account is not known"
    elif accounts and not (fc.get("uncalibrated") or {}).get("account"):   # an uncalibrated one names its account
        words += f"; for {fc.get('account')} only, other accounts left out"
    less = fc.get("fell")
    doubts = (["two weekly windows under one account's name"] if fc.get("two_windows") else []) + (
        [f"the percent fell from {less['was_pct']:.0f} to {less['pct']:.0f} % in one window"] if less else [])
    return level, words + (f"; not sure: {' and '.join(doubts)}, see brain usage quota" if doubts else "")


def _advice(fc: dict) -> tuple[str, str]:
    pace, pct = fc.get("pace") or {}, fc.get("pct_now")
    un = fc.get("uncalibrated")
    if un and "at_reset" not in pace:
        w5 = fc.get("window_5h")
        est = (f"; the 5h window is about {w5['pct_now']:.0f} % (estimated from its {w5['read_pct']:.0f} % reading)"
               if w5 else "; read get_usage, then brain usage quota --observe N --resets T")
        return "unknown", (f"uncalibrated: {_whose(un, 'this plan')} has {un['n']} of {un['needed']} converted "
                           f"readings, the {fc['window']} window is not converted (a reading needs "
                           f"${MIN_USD:g} of ledger cost since its window started to convert"
                           + (f"; {un['set_aside']} set aside: under ${GUARD_MIN_USD:g} of the account's own cost "
                              "beside them, or too much that names no account" if un.get("set_aside") else "")
                           + f"){est}")
    if pct is None or "at_reset" not in pace:
        return "unknown", ("read get_usage, then brain usage quota --observe N --resets T" if not fc["readings"]
                           else "a reading needs $%g of ledger cost since its window started to convert" % MIN_USD
                           if not fc.get("conversion") else "no reading in this window: note one")
    live_full = pct + ((fc.get("live") or {}).get("left_pct") or 0) >= 100
    if pace["at_reset"] >= 100 or live_full:
        return "none", "open no new wave, finish the live ones"
    stop = fc.get("quota_stop") or {"pct": WARN, "mode": "auto"}
    if stop.get("set") and pct >= stop["pct"]:   # the week now at a stop a mode sets (none set: as before)
        return "none", (f"the quota stop is reached ({stop['pct']:g} %, run mode {stop['mode']}): open no new wave, "
                        "finish the live ones")
    if pace["at_reset"] >= stop["pct"]:
        return "p0p1", "open only P0/P1 waves"
    q = fc.get("queue")
    return "room", ("room for waves" + (f": about {q['fit']} of the {q['items']} startable P0/P1 item(s) fit"
                                        if q and q["items"] else ""))


def _whose(un: dict, plan: str) -> str:
    """The plan an uncalibrated conversion is of, on its account when another was set apart."""
    return (un["plan"] or plan) + (f" on {un['account']}" if un.get("account") else "")


def _account_lines(fc: dict) -> list[str]:
    """What the forecast left out, could not attribute or cannot tell apart; [] with one account."""
    a, two, less, out = fc.get("accounts") or {}, fc.get("two_windows"), fc.get("fell"), []
    if a.get("unknown"):
        out.append("  account   this session's account is not known: the readings and the spending of every account "
                   f"are counted ({', '.join(a['unknown'])}); brain seat says why")
    elif a:
        parts = [f"{usage.usd(usd)} of {name} left out" + (
            f", {a['others_readings'][name]} reading(s) of {name} too" if a["others_readings"][name] else "")
            for name, usd in a["others"].items()]
        if a["loose_usd"]:
            parts.append(f"{usage.usd(a['loose_usd'])} that names no account counted, but not in the conversion")
        if a["loose_readings"]:
            parts.append(f"{a['loose_readings']} reading(s) with no account not converted" + (
                ", the latest is the percent now" if a.get("loose_used") else ""))
        out.append(f"  account   {fc['account']}: {'; '.join(parts)} (spending since "
                   f"{a['since'].replace('T', ' ')[:16]} UTC)")
    if two:
        t = {k: v.replace("T", " ")[:16] for k, v in two.items()}
        out.append(f"  windows   the reading of {t['at']} gives another reset ({t['resets']}) than the one of "
                   f"{t['was_at']}, whose window ran to {t['was_resets']} UTC: two accounts under one name, or a "
                   "window that moved; the percent per $ and the pace may mix them (a seat that keeps its login "
                   "tells them apart: brain seat)")
    if less:
        out.append(f"  fell      from {less['was_pct']:.0f} % ({less['was_at'].replace('T', ' ')[:16]} UTC) to "
                   f"{less['pct']:.0f} % ({less['at'].replace('T', ' ')[:16]} UTC) with one reset: two accounts under "
                   "one name, or the provider gave some back; the percent per $ and the pace may mix them")
    return out


def line(fc: dict) -> str:
    """The one line brain status and the cockpit show."""
    pace, pct, r = fc.get("pace") or {}, fc.get("pct_now"), fc.get("reading")
    if pct is None:
        last = f"; {fc['readings']} reading(s), none converted" if fc["readings"] else ""
        return f"{fc['window']}: not known{last}; {fc['advice']} (brain usage quota)"
    head = f"{fc['window']} {pct:.0f} % now" + (
        f" (read {r['pct']:.0f} % at {r['at'][11:16]} UTC)" if r else " (estimated: no reading in this window)")
    if "at_reset" not in pace:
        return f"{head}; {fc['advice']} (brain usage quota)"
    reset = when(_dt(fc["resets"]))[:-4]
    if pace.get("full_at"):
        trend = (f"at the last {pace['hours']} h's pace 100 % on {when(_dt(pace['full_at']))[:-4]}, before the reset "
                 f"{reset} UTC")
    else:
        trend = f"at the last {pace['hours']} h's pace {pace['at_reset']:.0f} % at the reset {reset} UTC"
    return f"{head}; {trend}: {fc['advice']} (brain usage quota)"


def render(fc: dict) -> list[str]:
    """``brain usage quota``: the forecast, then the readings the conversion used."""
    out = [f"quota ({fc['window']}, {fc['plan'] or 'plan unknown'}): {fc['line']}"]
    if fc.get("resets"):
        h = fc["hours_left"] or 0
        out.append(f"  reset     {when(_dt(fc['resets']))}, in {int(h // 24)} d {h % 24:.0f} h")
    out += _account_lines(fc)
    c = fc.get("conversion")
    u = fc.get("uncalibrated")
    if u:
        out.append(f"  convert   uncalibrated: {_whose(u, 'the plan in force')} has {u['n']} of {u['needed']} "
                   f"converted reading(s) (readings of other plans{' or accounts' if u.get('account') else ''} are not "
                   "used)")
    w5 = fc.get("window_5h")
    if w5:
        out.append(f"  5h window about {w5['pct_now']:.0f} % ("
                   f"{'a reading with no account, ' if w5.get('no_account') else ''}read {w5['read_pct']:.0f} % at "
                   f"{w5['at'].replace('T', ' ')[:16]} UTC, {usage.usd(w5['since_usd'])} spent since), resets "
                   f"{w5['resets'].replace('T', ' ')[:16]} UTC")
    if c:
        out.append(f"  convert   {c['pct_per_usd']:.4f} % per $ at API prices ({usage.usd(c['usd_per_pct'])} per 1 %; "
                   f"the {fc['window']} window is about {usage.usd(c['quota_usd'])}), median of {c['n']} reading(s) "
                   f"over {FACTOR_DAYS} d")
    r = fc.get("reading")
    if r:
        out.append(f"  reading   {r['pct']:.0f} % at {r['at'].replace('T', ' ')[:16]} UTC, "
                   f"{usage.usd(r['since_usd'])} spent since")
    p = fc.get("pace")
    if p:
        tail = (f" -> {p['at_reset']:.0f} % at the reset" if "at_reset" in p else "") + (
            f", 100 % on {when(_dt(p['full_at']))}" if p.get("full_at") else "")
        out.append(f"  pace      last {p['hours']} h {usage.usd(p['usd'])} ({usage.usd(p['usd_h'])}/h, "
                   f"{p['pct_h']:.2f} %/h){tail}")
    sh = fc.get("session_hour")
    if sh:
        out.append(f"  session-h {usage.usd(sh['usd'])} per session-hour at API prices, its agents included "
                   f"({sh['hours']} session-hour(s), {usage.usd(sh['total_usd'])} over {sh['days']} d)")
    lv = fc.get("live")
    if lv:
        out.append(f"  live      {lv['sessions']} session(s), {usage.usd(lv['last_hour_usd'])} in the last hour; "
                   f"what they serve has about {usage.usd(lv['left_usd'])} left"
                   + (f" ({lv['left_pct']:.1f} %)" if lv.get("left_pct") is not None else ""))
    q = fc.get("queue")
    if q:
        fit = (f"; {q['room_pct']:.0f} % left after the live sessions: {q['fit']} fit ({usage.usd(q['fit_usd'])})"
               if "room_pct" in q else "")
        out.append(f"  queue     {q['items']} startable P0/P1 item(s), {usage.usd(q['usd'])} estimated{fit}"
                   + (f"; first {', '.join(q['first'])}" if q["first"] else ""))
    out.append(f"  advice    {fc['advice']}")
    if c:
        out.append("  readings")
        out += [f"    {x['at'].replace('T', ' ')[:16]} UTC {x['pct']:.0f} % (resets {x['resets'][:16].replace('T', ' ')})"
                f"{' on ' + x['host'] if x.get('host') else ''}: {usage.usd(x['usd'])} since the window started, "
                f"{x['pct_per_usd']:.4f} %/$" for x in c["readings"][-5:]]
    return out


def save_status(fc: dict) -> None:
    """``<BRAIN_HOME>/usage/quota.json``: the last forecast, the cockpit's to read."""
    f = status_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"v": 1, **fc}, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, f)


def load_status() -> dict:
    """The last forecast written ({} without one): what the cockpit shows without computing."""
    try:
        data = json.loads(status_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def run(led: cost.Ledger, projs: list[projects.Project], now: datetime, window: str = "week",
        plan: bool = True, plans=None) -> dict:
    """The forecast for ``led`` (every project's rows: the quota is the account's) with the live sessions and
    ``projs``' queue when ``plan``, written to ``quota.json``."""
    readings = load_readings()
    account = reading_account(iso(now)[:10], cfg_usage=led.cfg_usage)
    named = named_accounts(readings, led.cfg_usage)
    rows = label(led.rows, readings, now, account, led.cfg_usage)
    live = queue = None
    if plan:
        est = estimator(led)
        live = live_of(led, now, est, _shares(rows, readings, account, named)[0])
        queue = queue_of(led, projs, live_of(led, now, est)["items"], est)   # an item served on any account is taken
    fc = forecast(rows, readings, now, window, live, queue, plans, account=account, named=named)
    try:
        save_status(fc)
    except OSError:
        pass
    return fc


def status_of(projs: list[projects.Project], root: Path | None, now: datetime, quick: bool = False) -> dict:
    """brain status's quota row: the ledger as it is (brain status scanned it for the tokens row) joined to
    ``projs``; ``quick``: its rows only, without the live sessions or the queue (no graph read)."""
    try:
        plans = usage.plans_from(config.load(root).get("usage")) if root else None
        if quick:
            cfg_usage, readings = config.load(root).data.get("usage"), load_readings()
            account = reading_account(iso(now)[:10], cfg_usage=cfg_usage)
            rows = label(list(usage.load().values()), readings, now, account, cfg_usage)
            fc = forecast(rows, readings, now, plans=plans, account=account,
                          named=named_accounts(readings, cfg_usage))
            save_status(fc)
            return fc
        return run(cost.load(projs, root, refresh=False), projs, now, plans=plans)
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}
