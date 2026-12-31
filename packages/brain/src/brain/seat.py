"""The seat (wi-brain-seat-identity; spec-brain-multi-seat § 3.1, OW-2): where an agent works, ``{machine, harness,
account}``, written ``<machine>/<harness>/<account>``. Zero token, standard library only.

  machine   this machine's name (brain.machine.name: ``$BRAIN_MACHINE``, else the host name).
  harness   the tool that runs the session (``claude-code``, ``cursor``...), a name ``[a-z0-9-]``.
  account   an alias the owner chooses for the account (brain.provenance.safe_alias: never an e-mail address, never
            an account id), with its ``provider`` and ``plan``, and its ``login``, the digest of the Claude account it
            names (wi-brain-seat-account-detect).

**Where the seats are declared.** ``<BRAIN_HOME>/machine.json`` holds an additive ``seats`` list, each entry
``{account, harness, provider, plan, default, login}``: the accounts that work on this machine. The **default seat** is
the entry marked ``default`` (else the only one); a session takes it when nothing else says. ``BRAIN_SEAT`` picks
another: an account alias, ``<harness>/<account>`` or the whole ``<machine>/<harness>/<account>`` (a seat of another
machine is refused). Without it, a session takes the seat whose ``login`` is the account it runs on. Which accounts exist and on which machine is the owner's: ``brain seat set`` prints the plan,
``--apply`` writes machine.json, outside an agent's shell only (brain.detail.refused).

**Where the seat is stamped.** A session record's ``account`` and ``seat`` (brain.provenance, which reads
:func:`current`), a quota reading's ``account`` (brain.quota.observe). The account of a session, the first that
gives one: what its snapshot captured, ``BRAIN_ACCOUNT``, the seat ``BRAIN_SEAT`` names, the seat of the account it runs
on, this machine's default seat, then config.json ``usage.accounts`` (the entry in force on the session's day). An old
row without a seat reads as this machine's default seat (:func:`of_row`).

**The account in use** (:func:`session_login`). ``login`` is a sha256 of the account's id (:func:`mark`): comparing is
all it is for, and the id itself is never kept, printed nor logged. Where a session's account is read depends on what
the session is (observed on 2026-12-24, Claude Code 2.1.293 and 2.1.355, Windows and Linux):

  the desktop app's    ``CLAUDE_CODE_ACCOUNT_UUID``, set for its sessions here and over SSH, in hooks and shells alike.
                       The CLI's login on the same machine may be another account.
  a terminal's or      no such variable: the account of the CLI's login, one field of its state file (``.claude.json``;
  an editor's          its credentials are in another file, never opened).
  one whose app file   not known, unless the variable and the CLI's login are the same account. When the app's file of
  names another        a session names another transcript (brain.sessions.host_for), it is a CLI started in that session's
  transcript           shell, which inherits the variable but answers with the CLI's login; or, for all this module can
                       tell, the app's own session just after a ``/clear``, a new id its file does not name yet. No
                       ``/clear`` was observed (none among the 155 app starts of one ledger): neither is guessed.

Anything else (an API key, a token, another provider, an entry point this module does not know, no session at all) is
an account not known, and reads as before: the default seat. Two cases cannot be told, and ``BRAIN_SEAT`` settles
them: a CLI run on credentials its hooks do not see (``CLAUDE_CODE_OAUTH_TOKEN``, which Claude Code takes out of their
environment; an ``apiKeyHelper``) reads as the login's account; a CLI started in an app's session where the app's files
are not read (over SSH, on macOS) reads as the app's.

The usage guard's lift (brain.accountlift) does not follow: it is the machine's, under its default seat, as the quota
the guard measures and the one allow.json are. A session whose seat moves keeps its claims (brain.claims.own) and the
answers to its questions (brain.msg.answers).

An account no seat keeps is taken for the default seat, as before, and said (:func:`notice`: once a day, by the
SessionStart health hook) with the line that settles it. While no seat keeps a login, ``brain seat`` alone looks at the
account in use, to print that line.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from . import faults, machine, paths, provenance

ENV = "BRAIN_SEAT"
FIELDS = ("account", "harness", "provider", "plan", "default", "login")   # a machine.json seats entry's keys
LOGIN_RE = re.compile(r"[0-9a-f]{64}")                # a seat's login: mark()'s digest
ACCOUNT_ID_RE = re.compile(provenance._UUID)          # an account's id, as Claude Code writes it
CLI_ENTRIES = ("cli", "sdk-cli", "claude-vscode")     # CLAUDE_CODE_ENTRYPOINT of what runs on the CLI's own login
# one of these set: the CLI answers with something else than its login, so its account is not known
OWN_CREDENTIALS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "CLAUDE_CODE_OAUTH_TOKEN",
                   "CLAUDE_CODE_API_KEY_FILE_DESCRIPTOR", "CLAUDE_CODE_OAUTH_TOKEN_FILE_DESCRIPTOR",
                   "CLAUDE_CODE_USE_ANTHROPIC_AWS", "CLAUDE_CODE_USE_MANTLE", "CLAUDE_CODE_USE_GATEWAY")
LOGIN_TRIES = 4          # reads of the CLI's state file, which it rewrites while it runs
LOGIN_WAIT = 0.02        # seconds between two
CLI_LOGIN = "cli"                                     # --login cli: the claude CLI's login on this machine
ANY_ACCOUNT = "@ACCOUNT"      # an example's alias: none holds an @, so brain seat refuses it as it is printed
# <machine>/<harness>/<account>, matched whole (sr.schema.json seat): the account an alias (provenance.ALIAS_RE)
SEAT_RE = re.compile(rf"[a-z0-9-]{{1,40}}/{provenance.NAME_RE.pattern}/{provenance.ALIAS_RE.pattern}", re.S)


class SeatError(ValueError):
    """A seat that cannot be declared or picked (an alias that is not one, a seat of another machine...)."""


@dataclass(frozen=True)
class Seat:
    machine: str
    harness: str
    account: str
    provider: str = ""
    plan: str = ""
    default: bool = False
    login: str = ""

    def __str__(self) -> str:
        return f"{self.machine}/{self.harness}/{self.account}"

    def entry(self) -> dict:
        """Its machine.json ``seats`` entry (the machine is the file's own)."""
        out = {"account": self.account, "harness": self.harness}
        out.update({k: v for k, v in (("provider", self.provider), ("plan", self.plan)) if v})
        return {**out, **({"default": True} if self.default else {}), **({"login": self.login} if self.login else {})}


def _now():
    return faults.now()


def _login(value) -> str:
    return value if isinstance(value, str) and LOGIN_RE.fullmatch(value) else ""


def _harness(value) -> str:
    v = value.strip().lower() if isinstance(value, str) else ""
    return v if provenance.NAME_RE.fullmatch(v) else ""


def text(machine_name: str, harness: str, account: str) -> str:
    """The seat's string form, '' when one of its parts is unknown or not one (an alias that is not one)."""
    m, h, a = machine.normalize(machine_name), _harness(harness), provenance.safe_alias(account)
    return f"{m}/{h}/{a}" if m and h and a else ""


def _load(f: Path | None = None) -> dict:
    try:
        data = json.loads((f or machine.machine_file()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _entry(r) -> Seat | None:
    """A machine.json seats entry read, None when its account is not an alias or its harness not a name."""
    if not isinstance(r, Mapping) or not provenance.safe_alias(r.get("account")):
        return None
    h = provenance.HARNESS if r.get("harness") in (None, "") else _harness(r.get("harness"))
    if not h:
        return None
    return Seat(machine.name(), h, r["account"], provenance._name(r.get("provider")), provenance._plan(r.get("plan")),
                r.get("default") is True, _login(r.get("login")))


def declared(data: Mapping | None = None) -> list[Seat]:
    """This machine's seats from machine.json's ``seats`` (``data`` when given): the entries whose account is an
    alias and whose harness is a name (``claude-code`` when it gives none), one per (harness, account); the default
    is the entry marked ``default`` (the first so marked), else the only entry."""
    rows = (data if data is not None else _load()).get("seats")
    out: list[Seat] = []
    for r in rows if isinstance(rows, list) else []:
        s = _entry(r)
        if s is not None and not any((o.harness, o.account) == (s.harness, s.account) for o in out):
            out.append(s)
    marked = next((i for i, s in enumerate(out) if s.default), None)
    if marked is None and len(out) == 1:
        marked = 0
    return [replace(s, default=i == marked) for i, s in enumerate(out)]


def default(seats: list[Seat] | None = None) -> Seat | None:
    """This machine's default seat, None when it declares none (or several and marks none)."""
    return next((s for s in (declared() if seats is None else seats) if s.default), None)


def pick(name: str, seats: list[Seat], harness: str = "") -> Seat:
    """The seat ``name`` (``BRAIN_SEAT``'s value) picks among ``seats``: an account alias (the one of ``harness`` if
    several), ``<harness>/<account>`` or ``<machine>/<harness>/<account>``. SeatError when it names none, or a
    seat of another machine."""
    parts = name.strip().split("/")
    if len(parts) == 3:
        if machine.normalize(parts[0]) != machine.name():
            raise SeatError(f"{ENV}={name}: a seat of {parts[0]}, not of this machine ({machine.name()})")
        parts = parts[1:]
    if len(parts) == 2:
        hit = [s for s in seats if s.harness == _harness(parts[0]) and s.account == parts[1]]
    elif len(parts) == 1:
        hit = [s for s in seats if s.account == parts[0]]
        hit = [s for s in hit if s.harness == harness] or hit if harness else hit
    else:
        hit = []
    if not hit:
        raise SeatError(f"{ENV}={name}: no such seat in {machine.machine_file().as_posix()} (brain seat lists them)")
    return hit[0]


def current(env: Mapping | None = None, harness: str = "", seats: list[Seat] | None = None) -> tuple[Seat | None, str]:
    """(the session's seat, where it comes from): the seat ``BRAIN_SEAT`` picks (``env``, the session's own; None:
    no environment read), else the seat that keeps the account the session runs on (``account``), else the default
    seat; (None, why) when there is none. A ``BRAIN_SEAT`` that picks none is no seat (said in the why), never the
    default: a session that asked for a seat never takes another's."""
    seats = declared() if seats is None else seats
    name = (env or {}).get(ENV) if env is not None else ""
    if name:
        try:
            return pick(str(name), seats, harness), ENV
        except SeatError as exc:
            return None, str(exc)
    if env is not None and harness in ("", provenance.HARNESS) and any(s.login for s in seats):
        mine = keeper(session_login(env), seats)
        if mine is not None:
            return mine, "account"
    d = default(seats)
    if d is not None and (not harness or d.harness == harness):
        return d, "default"
    if not seats:
        return None, f"no seat declared in {machine.machine_file().as_posix()} (brain seat set)"
    return None, "no default seat for this harness" if d is not None else "several seats and none is the default"


def of_row(row: Mapping, seats: list[Seat] | None = None) -> str:
    """The seat of a session record or a reading: its own ``seat`` when it is one, else this machine's default seat
    (an old row, from before seats), '' without one."""
    own = row.get("seat")
    if isinstance(own, str) and SEAT_RE.fullmatch(own):
        return own
    d = default(seats)
    return str(d) if d is not None else ""


# --- the Claude account in use (wi-brain-seat-account-detect) ---

def mark(account_id) -> str:
    """The digest a seat keeps of a Claude account's id, '' for what is not one."""
    v = account_id.strip().lower() if isinstance(account_id, str) else ""
    return hashlib.sha256(f"{v}\0claude account".encode()).hexdigest() if ACCOUNT_ID_RE.fullmatch(v) else ""


def cli_login() -> str:
    """The account of the claude CLI's login on this machine (:func:`mark`), '' without one: ``accountUuid`` in its
    state file, the one field looked at."""
    own = os.environ.get("CLAUDE_CONFIG_DIR")
    data = None
    for n in range(LOGIN_TRIES):
        if n:
            time.sleep(LOGIN_WAIT)
        try:
            data = json.loads(((Path(own) if own else Path.home()) / ".claude.json").read_bytes())
            break
        except (FileNotFoundError, RuntimeError):   # RuntimeError: no home folder
            break
        except (OSError, ValueError):   # being rewritten: half of it, or held by its writer (Windows)
            continue
    acct = data.get("oauthAccount") if isinstance(data, dict) else None
    return mark(acct.get("accountUuid")) if isinstance(acct, dict) else ""


def _unnamed(env: Mapping) -> bool:
    """The desktop app's file of ``env``'s session names another transcript: a CLI started in that session's shell,
    whose variables it inherits, or the session itself just after a /clear."""
    from . import sessions
    return bool(sessions.here(env)["host_id"]) and not sessions.host_for(env=env)


def session_login(env: Mapping) -> str:
    """The Claude account the session of ``env`` runs on (:func:`mark`), '' when it cannot be known (the module's
    docstring says from where)."""
    if provenance.provider_from_env(env):
        return ""
    own = mark(env.get("CLAUDE_CODE_ACCOUNT_UUID"))
    if own and not _unnamed(env):
        return own
    if any(env.get(k) for k in OWN_CREDENTIALS):   # a CLI on a key of its own, one started in an app's session too
        return ""
    if own:
        return own if own == cli_login() else ""
    return cli_login() if env.get("CLAUDE_CODE_ENTRYPOINT") in CLI_ENTRIES else ""


def keeper(login: str, seats: list[Seat]) -> Seat | None:
    """The Claude Code seat that keeps the account ``login``, the default first if a hand gave it to several."""
    hit = [s for s in seats if login and s.login == login and s.harness == provenance.HARNESS]
    return next((s for s in hit if s.default), hit[0] if hit else None)


@dataclass(frozen=True)
class Use:
    """The Claude account in use here: the session's, else (the owner's own terminal) the claude CLI's login."""
    login: str
    session: bool
    seat: Seat | None      # the seat that keeps it
    default: Seat | None   # this machine's default seat

    @property
    def unkept(self) -> bool:
        """No seat keeps it, and it would pass in silence for the default seat, which keeps another account."""
        return self.seat is None and self.default is not None and bool(self.default.login)

    def words(self) -> list[str]:
        """The owner's command that gives it to a seat, less its --apply. A session's is its digest: the owner types
        it in a terminal, where the CLI's login may be another account."""
        return ["brain", "seat", "set", ANY_ACCOUNT, "--login", self.login if self.session else CLI_LOGIN]

    def line(self) -> str:
        """The command as typed: the alias quoted, since a bare @NAME is a splat in PowerShell."""
        return " ".join([f"'{w}'" if w == ANY_ACCOUNT else w for w in self.words()] + ["--apply"])

    def nobody(self) -> str:
        """That no seat keeps it, and who settles it: the sentence before the command."""
        whose = "this session runs on a Claude account" if self.session else \
            "the claude CLI's login here is a Claude account"
        return (f"{whose} that no seat of this machine keeps: the owner runs, in their own terminal, with their alias "
                f"of that account in place of {ANY_ACCOUNT} (and --default if it is now this machine's):")

    def said(self) -> str:
        """What the owner should know of it, '' when the default seat is the account in use, or keeps none and reads
        as before."""
        if self.unkept:
            return (f"{self.nobody()} {self.line()}. Until then it counts as the default seat's (claims, session "
                    "records, quota readings)")
        if self.seat is not None and self.default is not None and self.seat != self.default:
            whose = "this session" if self.session else "the claude CLI's login here"
            return f"{whose} is on the seat {self.seat}, not the default one, {self.default}"
        return ""


def in_use(env: Mapping, seats: list[Seat] | None = None) -> Use | None:
    """The Claude account in use here, None when it cannot be known, or when ``BRAIN_SEAT`` is set: the owner said
    which seat, and nothing contradicts it."""
    from . import gestures
    if env.get(ENV):
        return None
    seats = declared() if seats is None else seats
    session = any(env.get(k) for k in gestures.AGENT_ENV)
    login = session_login(env) if session else cli_login()
    return Use(login, session, keeper(login, seats), default(seats)) if login else None


def beside_default(env: Mapping, seats: list[Seat] | None = None) -> Use | None:
    """:func:`in_use` once a seat keeps a login: before, there is nothing to compare, and nothing more is read."""
    seats = declared() if seats is None else seats
    return in_use(env, seats) if any(s.login for s in seats) else None


def notice(env: Mapping) -> list[str]:
    """The SessionStart line of a session on an account no seat keeps ([] otherwise), once a UTC day for each account:
    a session that drops it does not bury it, and one that nobody reads (``claude -p``, a program's) does not count as
    told. No alias is in it, since it enters the context of any project's session;
    ``<BRAIN_HOME>/cache/seat-unkept.json`` (derived) dates it."""
    use = beside_default(env)
    if use is None or not use.session or not use.unkept:
        return []
    f, today = paths.brain_home() / "cache" / "seat-unkept.json", _now().strftime("%Y-%m-%d")
    said = {k: v for k, v in _load(f).items() if v == today}
    if use.login in said:
        return []
    if str(env.get("CLAUDE_CODE_ENTRYPOINT")).startswith("sdk-"):
        return [use.said()]
    from . import stateio
    with contextlib.suppress(OSError):   # not remembered: the next session says it again
        stateio.write_atomic(f, json.dumps({**said, use.login: today}) + "\n")
    return [use.said()]


# --- brain seat set: a plan, then an apply ---

@dataclass(frozen=True)
class Change:
    file: Path
    before: list[dict]
    after: list[dict]
    what: str
    login: str = ""   # whose Claude account the seat will keep, in words, when --login asks for one

    def as_dict(self) -> dict:
        return {"file": self.file.as_posix(), "what": self.what, "before": self.before, "after": self.after,
                "changed": self.before != self.after}

    def line(self) -> str:
        if self.before == self.after:
            return f"{self.what}: nothing to change in {self.file.as_posix()}"
        return f"{self.what} in {self.file.as_posix()}"


def plan(account: str, harness: str = "", provider: str = "", plan_label: str = "", make_default: bool = False,
         remove: bool = False, login: str = "") -> Change:
    """The change ``brain seat set`` would make to machine.json's ``seats``: the seat (``harness``, default
    ``claude-code``; ``account`` an alias) added or updated (provider, plan, default), or removed. ``login``: the Claude
    account it keeps, ``cli`` for the claude CLI's login here or the digest a session printed; none is kept unasked,
    since the login of the owner's terminal may not be the account of the app's sessions. SeatError for an alias that
    is not one, a harness that is not a name, a login that is not one, a seat to remove that is not there."""
    h = _checked(account, harness, provider, plan_label)
    kept = _asked_login(login, h, remove)
    before = [s.entry() for s in declared()]
    key = (h, account)
    old = next((e for e in before if (e["harness"], e["account"]) == key), None)
    where = f"{machine.name()}/{h}/{account}"
    if remove:
        if old is None:
            raise SeatError(f"{h}/{account}: no such seat on {machine.name()}")
        after = [e for e in before if e is not old]
        orphan = old.get("default") and len(after) > 1   # one left is the default by itself; several: none is
        return Change(machine.machine_file(), before, after, f"remove the seat {where}" + (
            "; it was the default and no other is: mark one with --default" if orphan else ""))
    new = _merged(old or {}, Seat(machine.name(), h, account, provenance._name(provider),
                                  provenance._plan(plan_label), make_default or not before, kept))
    after = [new if (e["harness"], e["account"]) == key else _without_login(_undefault(e, make_default), kept)
             for e in before]
    after += [] if old else [new]
    what = f"{'update' if old else 'add'} the seat {where}" + (" (the default)" if new.get("default") else "")
    return Change(machine.machine_file(), before, after, what, _whose(kept, old or {}, before) if kept else "")


def _asked_login(login: str, harness: str, remove: bool) -> str:
    """The digest ``--login`` names, '' when it is not given; SeatError for another value, never repeated: it may be
    the account's id."""
    if not login:
        return ""
    if remove:
        raise SeatError("--login keeps an account, --remove takes the seat away: one or the other")
    if harness != provenance.HARNESS:
        raise SeatError(f"--login keeps a Claude account: for the harness {provenance.HARNESS} alone")
    if login == CLI_LOGIN:
        kept, why = cli_login(), "--login cli: the claude CLI holds no account's login here (claude auth login)"
    else:
        kept, why = _login(login), (f"--login takes {CLI_LOGIN}, or the 64 characters brain seat prints in a session "
                                    "(never an account's id nor an e-mail address)")
    if not kept:
        raise SeatError(why)
    return kept


def _whose(kept: str, old: dict, before: list[dict]) -> str:
    """The account a seat will keep, in words: whose it is, seen from here, and what it takes the place of."""
    here = cli_login()
    whose = "the claude CLI's login here (claude auth status says whose it is)" if kept == here else \
        "that of the session that printed it" + (", not the claude CLI's login here" if here else "")
    place = "; in place of the one it kept" if old.get("login") not in (None, kept) else ""
    taken = "".join(f"; taken from the seat {machine.name()}/{e['harness']}/{e['account']}" for e in before
                    if e is not old and e.get("login") == kept)
    return whose + place + taken


def _without_login(entry: dict, login: str) -> dict:
    """``entry`` without the account ``login``, which another seat takes: an account is one seat's."""
    return {k: v for k, v in entry.items() if k != "login" or v != login}


def _merged(old: dict, given: Seat) -> dict:
    """The entry ``given`` names, what it leaves empty kept from ``old`` (an update keeps what it does not name)."""
    return Seat(given.machine, given.harness, given.account, given.provider or old.get("provider", ""),
                given.plan or old.get("plan", ""), given.default or bool(old.get("default")),
                given.login or old.get("login", "")).entry()


def _undefault(entry: dict, other_is_default: bool) -> dict:
    return {k: v for k, v in entry.items() if k != "default"} if other_is_default else entry


def _private(value: str) -> bool:
    """Whether ``value`` holds the shape of an account's id or an e-mail address."""
    return "@" in value or bool(ACCOUNT_ID_RE.search(value))


def _checked(account: str, harness: str, provider: str, plan_label: str) -> str:
    """The harness's name once each value is one (SeatError for the first that is not)."""
    h = _harness(harness or provenance.HARNESS)

    def said(v: str) -> str:   # what may be an account's id or an e-mail address is never printed back
        return "what was typed" if _private(v) else repr(v)
    for bad, why in ((not provenance.safe_alias(account), f"{said(account)}: an alias (letters, digits, '.', '-', '_'; "
                                                          "never an e-mail address or an account id)"),
                     (not h or _private(harness), f"{said(harness)}: a harness name ([a-z0-9-], no account id)"),
                     (provider and (not provenance._name(provider) or _private(provider)),
                      f"{said(provider)}: a provider name ([a-z0-9-], no account id)"),
                     (plan_label and (not provenance._plan(plan_label) or _private(plan_label)),
                      f"{said(plan_label)}: a plan's label (no '@', no account id, 40 characters at most)")):
        if bad:
            raise SeatError(why)
    return h


def apply(change: Change) -> None:
    """machine.json's ``seats`` replaced by the plan's, every other key kept (written atomically). SeatError when
    machine.json changed since the plan, cannot be written, or holds no identity (a doubt on it: brain doctor). The
    entries declared() cannot read (an alias that is not one, a harness that is not a name) are kept as they were."""
    from . import config, stateio

    if not _load(change.file).get("name"):   # no first sight yet: written first, so the identity keeps its local id
        machine.identity(config.load().data)
    data = _load(change.file)
    if not data.get("name"):   # a doubt wrote no first sight: seats alone would stand for an identity forever
        raise SeatError(f"{change.file.as_posix()} holds no first sight of this machine (a doubt on its identity): "
                        "brain doctor says which; seats once it is cleared")
    if [s.entry() for s in declared(data)] != change.before:
        raise SeatError(f"{change.file.as_posix()} changed since the plan: run brain seat set again")
    rows = data.get("seats")
    unread = [r for r in rows if _entry(r) is None] if isinstance(rows, list) else []
    data["seats"] = change.after + unread
    data.setdefault("v", machine.V)
    try:
        stateio.write_atomic(change.file, json.dumps(data, indent=1) + "\n")
    except OSError as exc:
        raise SeatError(f"{change.file.as_posix()}: {exc}") from exc
