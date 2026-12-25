"""wi-brain-seat-account-detect: a seat keeps its Claude account's digest (machine.json seats[].login), so a session
takes the seat of the account it runs on; an account no seat keeps is said once a day with the line that settles it,
and blocks nothing. Every id, alias and login file here is invented."""

import hashlib
import io
import json
import os
import shlex
from datetime import datetime, timezone
from pathlib import Path

import pytest
from brain import (
    accountlift,
    capture,
    claims,
    classes,
    cli,
    launch,
    machine,
    msg,
    planclaims,
    provenance,
    quota,
    seat,
    stacks,
    tiers,
    usage,
)

RAW = "4c4c4544-0000-1111-2222-b3c04f4e3233"        # an invented install id
WORK = "0f1e2d3c-4b5a-6978-8a9b-0c1d2e3f4a5b"       # three invented accounts
HOME = "1a2b3c4d-5e6f-7081-92a3-b4c5d6e7f809"
OTHER = "2b3c4d5e-6f70-8192-a3b4-c5d6e7f8091a"
ADDRESS = "ada" + "@" + "example.org"
SID, NESTED = "aaaabbbb-1111-2222-3333-444455556666", "ccccdddd-1111-2222-3333-444455556666"
HOST = "local_12345678-1111-2222-3333-444455556666"
APP = {"CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "claude-desktop"}
TERMINAL = {"CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "cli"}


def app(account):
    return {**APP, "CLAUDE_CODE_ACCOUNT_UUID": account}


@pytest.fixture
def box(monkeypatch, brain_home):
    """A machine named box1 (an invented install id), its BRAIN_HOME and its Claude Code folder the test's."""
    monkeypatch.setenv("BRAIN_MACHINE", "box1")
    monkeypatch.setattr(machine, "_os", lambda: "windows")
    monkeypatch.setattr(machine, "_install_id_raw", lambda system: RAW)
    brain_home.mkdir(parents=True, exist_ok=True)
    return brain_home


def seats(home, *entries):
    f = home / "machine.json"
    f.write_text(json.dumps({"v": 1, "name": "box1", "anchor": "a" * 64, "local_id": "l" * 32,
                             "since": "2026-12-01T00:00:00Z", "seats": list(entries)}), encoding="utf-8")
    return f


def two(home):
    """work, the default, and home, each with its account."""
    return seats(home, {"account": "work", "default": True, "login": seat.mark(WORK)},
                 {"account": "home", "login": seat.mark(HOME)})


def login(account=None, **more):
    """The claude CLI's state file, with what else it holds beside the account."""
    f = Path(os.environ["CLAUDE_CONFIG_DIR"]) / ".claude.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"numStartups": 3, **({"oauthAccount": {"accountUuid": account, "emailAddress": ADDRESS}}
                                                  if account else {}), **more}), encoding="utf-8")
    return f


def picked(env):
    s, why = seat.current(env)
    return (s.account if s else None), why


# --- the digest ---

def test_the_digest_compares_an_account_and_gives_nothing_back():
    got = seat.mark(WORK)
    assert seat.LOGIN_RE.fullmatch(got) and got == seat.mark(WORK.upper()) == seat.mark(f" {WORK}\n")
    assert got != seat.mark(HOME) and WORK.replace("-", "") not in got
    assert got != hashlib.sha256(WORK.encode()).hexdigest()   # its own domain: no other tool's digest of the id
    for bad in ("", None, 7, "work", ADDRESS, WORK[:-1], got):
        assert seat.mark(bad) == "", bad


# --- 2. a session takes the seat of its account ---

def test_an_app_session_takes_the_seat_of_the_account_it_runs_on(box):
    two(box)
    assert picked(app(HOME)) == ("home", "account") and picked(app(WORK)) == ("work", "account")
    assert picked({}) == ("work", "default") and picked(None) == ("work", "default")   # no session said: as before


def test_brain_seat_still_wins(box):
    two(box)
    assert picked({**app(HOME), "BRAIN_SEAT": "work"}) == ("work", "BRAIN_SEAT")
    got, why = seat.current({**app(HOME), "BRAIN_SEAT": "nope"})
    assert got is None and "no such seat" in why   # a seat asked for and not there is no seat, never the account's


def test_a_seat_with_no_account_reads_as_before_and_nothing_more_is_read(box, monkeypatch):
    seats(box, {"account": "work", "default": True}, {"account": "home"})
    login(HOME)
    monkeypatch.setattr(seat, "cli_login", lambda: pytest.fail("the login file read"))
    monkeypatch.setattr("brain.sessions.host_for", lambda *a, **k: pytest.fail("the app's files read"))
    for env in (app(HOME), {**app(HOME), "CLAUDE_CODE_HOST_SESSION_ID": HOST}, TERMINAL):
        assert picked(env) == ("work", "default")
        assert seat.notice(env) == []


def test_a_terminal_session_takes_the_cli_logins_seat(box):
    two(box)
    login(HOME)
    for entry in ("cli", "sdk-cli", "claude-vscode"):
        assert picked({**TERMINAL, "CLAUDE_CODE_ENTRYPOINT": entry}) == ("home", "account")
    login(WORK)
    assert picked(TERMINAL) == ("work", "account")


@pytest.mark.parametrize("env", [
    {"CLAUDE_CODE_ENTRYPOINT": "claude-desktop"},        # an app session that says no account: the app's, unknown
    {"CLAUDE_CODE_ENTRYPOINT": "sdk-py"},                # a program's own credentials
    {"CLAUDE_CODE_ENTRYPOINT": "cli", "ANTHROPIC_API_KEY": "x"},
    {"CLAUDE_CODE_ENTRYPOINT": "cli", "ANTHROPIC_AUTH_TOKEN": "x"},
    {"CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_CODE_OAUTH_TOKEN": "x"},
    {"CLAUDE_CODE_ENTRYPOINT": "cli", "CLAUDE_CODE_USE_BEDROCK": "1"},
    {"CLAUDE_CODE_USE_VERTEX": "1", "CLAUDE_CODE_ACCOUNT_UUID": HOME},
    {}])                                                 # no session at all: the owner's own terminal
def test_an_account_that_cannot_be_known_is_not_guessed_from_the_login(box, env):
    two(box)
    login(HOME)
    assert picked(env) == ("work", "default") and seat.notice(env) == []


def test_a_session_the_apps_file_does_not_name_is_on_an_account_not_known(box, tmp_path, monkeypatch):
    """Two sessions look the same there: a CLI started in the app session's shell, which inherits its variable but
    answers with the CLI's login (observed on 2026-12-24), and the app's own session after a /clear, a new id its file
    may not name yet. Neither account is guessed, unless both are the same one."""
    seats(box, {"account": "lab", "default": True, "login": seat.mark(OTHER)}, {"account": "work", "login": seat.mark(WORK)},
          {"account": "home", "login": seat.mark(HOME)})
    login(HOME)
    d = tmp_path / "appdata" / "Claude-Data" / "c" / "claude-code-sessions" / "a" / "o"
    d.mkdir(parents=True)
    (d / f"{HOST}.json").write_text(json.dumps({"sessionId": HOST, "cliSessionId": SID}), encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    env = {**app(WORK), "CLAUDE_CODE_HOST_SESSION_ID": HOST}
    assert picked({**env, "CLAUDE_CODE_SESSION_ID": SID}) == ("work", "account")
    unnamed = {**env, "CLAUDE_CODE_SESSION_ID": NESTED}
    assert picked(unnamed) == ("lab", "default") and seat.in_use(unnamed) is None
    login(RAW)   # an account no seat keeps, in the CLI: no line is handed out for it, nor for the inherited one
    assert picked(unnamed) == ("lab", "default") and seat.notice(unnamed) == []
    login(WORK)
    assert picked(unnamed) == ("work", "account")
    for own in seat.OWN_CREDENTIALS:   # a CLI on a key of its own is on neither account
        assert picked({**unnamed, own: "x"}) == ("lab", "default"), own
    login()
    assert picked(unnamed) == ("lab", "default")


def test_the_login_file_is_read_by_its_one_field(box, monkeypatch):
    """brain.classes.SOURCES' closed list, held by the reader."""
    login(HOME)
    seen = set()

    class Seen(dict):
        def __init__(self, data, at=""):
            super().__init__(data)
            self.at = at

        def get(self, key, default=None):
            seen.add(self.at + key)
            v = super().get(key, default)
            return Seen(v, f"{key}.") if isinstance(v, dict) else v
    real = json.loads
    monkeypatch.setattr(seat.json, "loads", lambda text: Seen(real(text)))
    assert seat.cli_login() == seat.mark(HOME) and seen == {"oauthAccount", "oauthAccount.accountUuid"}
    assert classes.outside("claude-state", seen) == []
    assert classes.outside("claude-state", {"oauthAccount.emailAddress", "primaryApiKey", "projects"}) == [
        "oauthAccount.emailAddress", "primaryApiKey", "projects"]


def test_the_account_is_claude_codes_no_other_harness_takes_it(box):
    seats(box, {"account": "ide", "harness": "cursor", "default": True}, {"account": "home", "login": seat.mark(HOME)})
    assert picked(app(HOME)) == ("home", "account")
    assert seat.current(app(HOME), "cursor")[0].account == "ide"


def test_a_login_file_caught_while_the_cli_rewrites_it_is_read_again(box, monkeypatch):
    two(box)
    f = login(HOME)
    whole = f.read_bytes()
    f.write_bytes(whole[:40])
    waits = []

    def wait(s):
        waits.append(s)
        f.write_bytes(whole)
    monkeypatch.setattr(seat.time, "sleep", wait)
    assert picked(TERMINAL) == ("home", "account") and waits == [seat.LOGIN_WAIT]
    f.unlink()   # no login: said at once
    assert picked(TERMINAL) == ("work", "default") and len(waits) == 1


@pytest.mark.parametrize("text", ["", "{", "[]", '{"oauthAccount": []}', '{"oauthAccount": {"accountUuid": 7}}'])
def test_a_login_file_that_says_no_account_is_no_account(box, text):
    two(box)
    login().write_text(text, encoding="utf-8")
    assert seat.cli_login() == "" and picked(TERMINAL) == ("work", "default")


# --- 3. an account no seat keeps ---

def test_an_account_no_seat_keeps_is_said_once_a_day_with_its_line_and_blocks_nothing(box, monkeypatch):
    two(box)
    day = [datetime(2026, 12, 24, 9, tzinfo=timezone.utc)]
    monkeypatch.setattr(seat, "_now", lambda: day[0])
    env = app(OTHER)
    [said] = seat.notice(env)
    assert f"brain seat set '@ACCOUNT' --login {seat.mark(OTHER)} --apply" in said
    for private in (OTHER, "work", "home", ADDRESS):   # the line goes into a session's context and its transcript
        assert private not in said.replace("Claude Code", "")
    assert seat.notice(env) == []                       # the next session of the day
    assert seat.notice(app(RAW)) != []                  # another account is another line
    day[0] = datetime(2026, 12, 25, 0, 1, tzinfo=timezone.utc)
    assert len(seat.notice(env)) == 1                   # still not settled the day after
    assert picked(env) == ("work", "default")           # taken for the default seat as before, no longer in silence
    assert claims.my_seat(env) == "box1/claude-code/work" == msg.me(env).seat


def test_a_run_nobody_reads_does_not_use_up_the_days_notice(box):
    two(box)
    login(OTHER)
    for _ in range(2):
        assert len(seat.notice({**TERMINAL, "CLAUDE_CODE_ENTRYPOINT": "sdk-cli"})) == 1
    assert len(seat.notice(TERMINAL)) == 1 and seat.notice(TERMINAL) == []


def test_nothing_is_said_for_a_known_account_nor_without_a_default_that_keeps_one(box):
    two(box)
    assert seat.notice(app(HOME)) == seat.notice(app(WORK)) == []
    assert seat.notice({**app(OTHER), "BRAIN_SEAT": "home"}) == []   # the owner said which seat
    seats(box)
    assert seat.notice(app(OTHER)) == []
    seats(box, {"account": "work", "default": True}, {"account": "home", "login": seat.mark(HOME)})
    assert seat.notice(app(OTHER)) == []   # work keeps no account: it reads as before, and may be this one


def test_the_notice_never_breaks_a_start(box, monkeypatch, capsys):
    two(box)
    (box / "cache").write_text("a file where the folder goes", encoding="utf-8")
    assert len(seat.notice(app(OTHER))) == 1   # nothing remembered: said again, never lost
    monkeypatch.setattr(seat, "notice", lambda env: 1 / 0)
    assert stacks.hook_main(["SessionStart"], io.StringIO("{}")) == 0
    assert "ZeroDivisionError" in (box / "ledger" / "errors.log").read_text(encoding="utf-8")


def test_the_session_start_hook_says_it(box, monkeypatch, capsys):
    two(box)
    for k, v in app(OTHER).items():
        monkeypatch.setenv(k, v)
    texts = []
    for _ in range(2):
        assert stacks.hook_main(["SessionStart"], io.StringIO("{}")) == 0
        out = capsys.readouterr().out
        texts.append(json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else "")
    assert "no seat of this machine keeps" in texts[0] and "no seat of this machine keeps" not in texts[1]


# --- 1. brain seat set --login: a plan, then the owner's apply ---

def test_set_keeps_the_cli_login_the_plan_shows_before(box, capsys):
    f = seats(box, {"account": "work", "plan": "Max", "default": True})
    login(WORK)
    assert cli.main(["seat", "set", "work", "--login", "cli"]) == 0
    out = capsys.readouterr().out
    assert "its Claude account: the claude CLI's login here" in out and "claude auth status" in out
    assert "login" not in json.loads(f.read_text(encoding="utf-8"))["seats"][0]   # the plan writes nothing
    assert cli.main(["seat", "set", "work", "--login", "cli", "--apply"]) == 0
    text = f.read_text(encoding="utf-8")
    assert json.loads(text)["seats"] == [{"account": "work", "harness": "claude-code", "plan": "Max", "default": True,
                                          "login": seat.mark(WORK)}]
    assert WORK not in text + capsys.readouterr().out and ADDRESS not in text


def test_the_line_a_session_prints_is_the_one_the_owner_runs(box, capsys, monkeypatch):
    """The owner's terminal has the CLI's login, not the app's account: the line carries the account itself."""
    seats(box, {"account": "work", "default": True})
    login(HOME)
    with monkeypatch.context() as m:
        for k, v in app(WORK).items():
            m.setenv(k, v)
        assert cli.main(["seat"]) == 0
        out = capsys.readouterr().out
        [line] = [x.split("brain ", 1)[1] for x in out.splitlines() if "--login" in x]
        words = shlex.split(line)
        assert words == ["seat", "set", "@ACCOUNT", "--login", seat.mark(WORK), "--apply"] and WORK not in out
        assert cli.main(words) == 1   # as printed: no alias holds an @
        words[2] = "work"
        assert cli.main(words) == 1   # an agent's shell: refused, the owner's line named whole
        assert f"brain seat set work --login {seat.mark(WORK)} --apply" in capsys.readouterr().err
    assert cli.main(words) == 0
    assert "not the claude CLI's login here" in capsys.readouterr().out   # the owner sees which one it is not
    assert picked(app(WORK)) == ("work", "account") and picked(TERMINAL) == ("work", "default")


def test_set_alone_never_guesses_the_account_and_an_update_keeps_it(box):
    f = seats(box)
    login(WORK)
    seat.apply(seat.plan("work"))   # the app may run on another account than this login: nothing kept unasked
    assert "login" not in json.loads(f.read_text(encoding="utf-8"))["seats"][0]
    seat.apply(seat.plan("work", login=seat.mark(WORK)))
    seat.apply(seat.plan("work", plan_label="Max"))
    seat.apply(seat.plan("home", make_default=True))
    assert [(s.account, s.login, s.default) for s in seat.declared()] == [("work", seat.mark(WORK), False),
                                                                          ("home", "", True)]


def test_an_account_goes_to_one_seat(box):
    two(box)
    change = seat.plan("lab", login=seat.mark(HOME))
    assert "taken from the seat box1/claude-code/home" in change.login
    seat.apply(change)
    assert [(s.account, bool(s.login)) for s in seat.declared()] == [("work", True), ("home", False), ("lab", True)]
    assert "in place of the one it kept" in seat.plan("work", login=seat.mark(OTHER)).login


def test_a_file_edited_by_hand_with_one_account_twice_takes_the_default(box):
    seats(box, {"account": "home", "login": seat.mark(HOME)}, {"account": "work", "default": True,
                                                               "login": seat.mark(HOME)})
    assert picked(app(HOME)) == ("work", "account")
    seats(box, {"account": "work", "default": True, "login": "not a digest"}, {"account": "home", "login": 7})
    assert [s.login for s in seat.declared()] == ["", ""] and picked(app(HOME)) == ("work", "default")


def test_set_refuses_what_is_no_login_without_repeating_it(box, capsys):
    f = seats(box)
    before = f.read_text(encoding="utf-8")
    for bad in (WORK, ADDRESS, "x" * 64, seat.mark(WORK)[:12]):
        assert cli.main(["seat", "set", "work", "--login", bad, "--apply"]) == 1
        said = capsys.readouterr()
        assert bad not in said.err + said.out and "--login" in said.err
    for args, why in ((["--login", "cli"], "claude auth login"),   # no login here
                      (["--harness", "cursor", "--login", seat.mark(WORK)], "claude-code"),
                      (["--remove", "--login", seat.mark(WORK)], "--remove")):
        assert cli.main(["seat", "set", "work", *args]) == 1
        assert why in capsys.readouterr().err
    assert f.read_text(encoding="utf-8") == before


# --- 4. said when the declared default is not the account in use ---

def test_brain_seat_says_the_default_is_not_the_account_in_use(box, capsys, monkeypatch):
    two(box)
    assert cli.main(["seat"]) == 0
    out = capsys.readouterr().out
    assert "seat     box1/claude-code/work (default, its Claude account kept)" in out and "account  " not in out
    login(HOME)   # the owner's own terminal: the CLI's login is the one in use there
    assert cli.main(["seat"]) == 0
    out = capsys.readouterr().out
    assert "the claude CLI's login here is on the seat box1/claude-code/home, not the default" in out
    for k, v in app(OTHER).items():
        monkeypatch.setenv(k, v)
    assert cli.main(["seat", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["session"] == {"seat": "box1/claude-code/work", "from": "default"}
    assert sorted(got) == ["file", "machine", "seats", "session"]   # no stable key added: the field is the file's alone
    assert sorted(got["seats"][0]) == ["account", "default", "harness", "seat"]
    monkeypatch.setenv("CLAUDE_CODE_ACCOUNT_UUID", HOME)
    assert cli.main(["seat", "--json"]) == 0
    text = capsys.readouterr().out
    assert json.loads(text)["session"] == {"seat": "box1/claude-code/home", "from": "account"}
    assert HOME not in text
    assert cli.main(["seat", "set", "home", "--login", seat.mark(HOME), "--json"]) == 0
    assert sorted(json.loads(capsys.readouterr().out)) == ["after", "applied", "before", "changed", "file", "what"]


def test_brain_seat_is_not_contradicted(box, capsys, monkeypatch):
    """The owner said which seat: no line that would give the account in use to another alias."""
    two(box)
    login(OTHER)
    for env in (app(OTHER), app(HOME), {}):
        assert seat.in_use({**env, "BRAIN_SEAT": "work"}) is None
        assert tiers._seat_in_use({**env, "BRAIN_SEAT": "work"}) == []
    for k, v in {**app(OTHER), "BRAIN_SEAT": "home"}.items():
        monkeypatch.setenv(k, v)
    assert cli.main(["seat"]) == 0
    out = capsys.readouterr().out
    assert "session  box1/claude-code/home (BRAIN_SEAT)" in out and "--login" not in out and "account  " not in out


def test_with_no_seat_the_example_is_one_the_command_refuses(box, capsys):
    """`brain seat set ACCOUNT`, pasted as printed, declared a seat named ACCOUNT."""
    login(WORK)
    assert cli.main(["seat"]) == 0
    out = capsys.readouterr().out
    assert "none declared: brain seat set '@ACCOUNT'," in out and "set ACCOUNT" not in out
    assert cli.main(["seat", "set", "@ACCOUNT"]) == 1


def test_the_doctor_and_the_launch_say_it_too(box, monkeypatch):
    def launched(env):
        cfg = type("C", (), {"data": {}})()
        c = launch.Ctx(box, cfg, launch.recipe({}, "box1"), None, env, "linux")
        return next(s for s in launch._seats(c) if s.name == "seat:claude-code")

    two(box)
    assert tiers._seat_in_use({}) == [] == tiers._seat_in_use(app(WORK))
    fine = launched(app(WORK))
    assert fine.state == launch.DONE and fine.line == "box1/claude-code/work, box1/claude-code/home"
    [warned] = tiers._seat_in_use(app(HOME))
    assert "this session is on the seat box1/claude-code/home, not the default" in warned
    step = launched(app(HOME))
    assert step.state == launch.DONE and "not the default" in step.line   # two accounts on one machine: a fact
    [warned] = tiers._seat_in_use(app(OTHER))
    assert "no seat of this machine keeps" in warned
    step = launched(app(OTHER))
    assert step.state == launch.TODO and step.commands == [
        f"brain seat set @ACCOUNT --login {seat.mark(OTHER)}", f"brain seat set @ACCOUNT --login {seat.mark(OTHER)} --apply"]
    login(OTHER)
    assert "--login cli" in launched({}).commands[0]   # the owner's own terminal
    seats(box, {"account": "work", "default": True}, {"account": "home", "login": seat.mark(HOME)})
    step = launched(app(OTHER))   # the default keeps none: it reads as before, and may be this account's
    assert (step.state, step.line, step.commands) == (launch.DONE, "box1/claude-code/work, box1/claude-code/home", [])
    monkeypatch.setattr(seat, "cli_login", lambda: pytest.fail("the login file read"))
    seats(box, {"account": "work", "default": True}, {"account": "home"})
    for env in (app(OTHER), TERMINAL, {}):   # no seat keeps an account: done, as before, and nothing more is read
        step = launched(env)
        assert (step.state, step.line, step.commands) == (launch.DONE, "box1/claude-code/work, box1/claude-code/home", [])
        assert tiers._seat_in_use(env) == []


# --- 5. what reads the seat follows it ---

def test_records_readings_claims_and_messages_follow_the_account(fixture_transcript, box, monkeypatch, tmp_path):
    two(box)
    t = tmp_path / "s.jsonl"
    t.write_bytes(fixture_transcript.read_bytes())
    for k, v in app(HOME).items():
        monkeypatch.setenv(k, v)
    payload = {"session_id": SID, "transcript_path": str(t)}
    assert capture.main(["stop"], stdin=io.StringIO(json.dumps(payload))) == 0
    text = (box / "sessions" / f"{SID}.json").read_text(encoding="utf-8")
    assert (json.loads(text)["account"], json.loads(text)["seat"]) == ("home", "box1/claude-code/home")
    assert HOME not in text and seat.mark(HOME) not in text
    now = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(usage, "now_utc", lambda: now)
    assert quota.observe(10, resets=quota.parse_time("2026-12-14T12:00Z", now))["account"] == "home"
    assert claims.my_seat() == msg.me().seat == "box1/claude-code/home"
    assert provenance.resolve("claude-opus-5-5", "2026-12-07", env=None)["account"] == "work"   # an old row: as before


def test_the_lift_of_the_usage_guard_stays_the_machines(box, monkeypatch):
    """The guard measures one quota for the machine and allow.json holds one lift, typed under the default seat: a
    session of another account that no longer took it would be refused, and the allow its refusal names not lift it."""
    two(box)
    for k, v in app(HOME).items():
        monkeypatch.setenv(k, v)
    assert accountlift._alias() == "work" and picked(app(HOME))[0] == "home"


def test_a_session_whose_seat_moves_keeps_its_own_claims():
    """Its logins declared, or the app switched, while it holds one: it is still the worker that took it."""
    c = claims.Claim("app", "wi-1", "box1/claude-code/work", session=SID)
    assert claims.own(c, "box1/claude-code/work", SID) and claims.own(c, "box1/claude-code/home", SID)
    for seat_, session in (("box1/claude-code/work", NESTED), ("box1/claude-code/work", ""),
                           ("box2/claude-code/work", SID), ("box1/cursor/work", SID)):
        assert not claims.own(c, seat_, session), (seat_, session)
    assert not claims.own(claims.Claim("app", "wi-1", "box1/claude-code/work"), "box1/claude-code/work", "")
    c.lease_until = "2099-01-01T00:00:00Z"
    view = planclaims.View(mode="on", seat="box1/claude-code/home", session=SID, rows=[c],
                           now=datetime(2026, 12, 24, tzinfo=timezone.utc))
    assert view.kind(c) == "mine" and planclaims.View(**{**vars(view), "session": NESTED}).kind(c) == "held"


# --- the two engines ---

def read_by_0_12_1(data):
    """machine.json's seats as brain 0.12.1 reads an entry (brain.seat._entry): its keys by name, the rest unseen."""
    return [{k: r.get(k) for k in ("account", "harness", "provider", "plan", "default")} for r in data["seats"]
            if isinstance(r, dict) and provenance.safe_alias(r.get("account"))]


def test_an_older_engine_reads_the_new_file_and_this_one_the_old(box):
    old = [{"account": "work", "harness": "claude-code", "plan": "Max", "default": True}]
    f = seats(box, *old)
    before = read_by_0_12_1(json.loads(f.read_text(encoding="utf-8")))
    seat.apply(seat.plan("work", login=seat.mark(WORK)))
    data = json.loads(f.read_text(encoding="utf-8"))
    assert data["v"] == 1 and read_by_0_12_1(data) == before
    data["seats"] = old   # what an older engine's brain seat set writes back: the account is gone, the seat is not
    f.write_text(json.dumps(data), encoding="utf-8")
    assert picked(app(HOME)) == ("work", "default") and seat.declared()[0].entry() == old[0]
