"""Stage 2 of a launch (brain.launch, brain launch; wi-brain-launch-recipe): the recipe of config.json hosts, each step
read from the machine, the owner's gestures printed and never run, the apply that resumes after a cut and changes
nothing the second time, the GitHub token never read nor shown."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest
from conftest import BRAIN, GIT_ENV, run_git
from test_capture import _bash
from test_projectclone import _config, _remote

from brain import cli, config, launch, lifecycle, machine, projects, queue, schedule, schema, seat, tiers

HOOKS = Path(launch.__file__).parent / "adapters" / "claude" / "hooks"
SECRET = "github_pat_11AAAA_made_up_for_this_test"   # a made-up value a tool might print  # gitleaks:allow

# What `gh api -i rate_limit` printed for an account's login on 2026-12-19 (gh 2.102.0), its ids taken out.
ACCOUNT = """\
HTTP/2.0 200 OK
Access-Control-Allow-Origin: *
Cache-Control: no-cache
Content-Type: application/json; charset=utf-8
Date: Sat, 19 Dec 2026 11:36:26 GMT
Server: github.com
X-Accepted-Oauth-Scopes: \n\
X-Github-Media-Type: github.v3; format=json
X-Oauth-Scopes: gist, read:org, repo, workflow
X-Ratelimit-Limit: 5000

{"resources":{"core":{"limit":5000}}}
"""
# The same for a fine-grained token, after GitHub's documentation: no scopes, and the expiry's header.
TOKEN = ACCOUNT.replace("X-Oauth-Scopes: gist, read:org, repo, workflow\n",
                        "Github-Authentication-Token-Expiration: 2027-02-01 09:00:00 UTC\n")
NO_EXPIRY = ACCOUNT.replace("X-Oauth-Scopes: gist, read:org, repo, workflow\n", "")
NO_LOGIN = "To get started with GitHub CLI, please run:  gh auth login\n"

REGISTRY = """\
home:
  root: .
  schedules:
    alerts-pass: {command: alerts --all --notify, every: 15m, at_logon: true}
  notify:
    channels: {ntfy: {type: ntfy, server: "https://ntfy.sh", topic_env: BRAIN_NTFY_TOPIC}}
    levels: {error: [ntfy], critical: [ntfy]}
lab:
  root: ../lab
  repos: [., ../engine]
other:
  root: ../other
"""
TIMER = {"name": "capture-timer", "project": "lab", "argv": ["python3", "tools/timer.py"],
         "expect": "^nothing to do$", "about": "the lab's hourly reading"}
RECIPE = {"projects": ["lab"], "github": "token", "item": "wi-box1-launch", "install": [TIMER]}


# the question that makes the answer mean « the private repos this login reads », its length first
LIST = ["api", "user/repos?visibility=private&per_page=100", "--jq", "arrays | length, .[].full_name"]


def listed(*names: str) -> tuple[int, str, str]:
    """gh's answer to that question."""
    return 0, "".join(f"{w}\n" for w in (len(names), *names)), ""


class Tools:
    """The machine's programs, faked: what each answers, the calls made, what a project's command installed."""

    def __init__(self):
        self.calls: list[list[str]] = []
        self.linger, self.gh = "no", (4, "", NO_LOGIN)
        self.claude = (1, json.dumps({"loggedIn": False, "authMethod": "none", "loginExpiresAt": None}), "")
        self.identity, self.helper, self.topic, self.installed = False, False, False, False
        self.preflight = (0, "ok       bash\n", "")
        self.slow: set[str] = set()
        self.garbage: set[str] = set()
        self.apply_code = self.plan_code = self.manager = 0
        self.envs: dict[str, dict] = {}
        self.reads: tuple | None = listed()      # the private repos GitHub lists for the login; None: no answer in time
        self.hidden: dict[str, tuple] = {}       # a repo asked by its name: gh's answer; not here, a public one
        self.user: tuple | None = (0, ACCOUNT, "")      # « who am I »: somebody; None: no answer in time
        self.gh_env: tuple | None = None         # what GitHub answers for a GH_TOKEN of the environment, when not self.gh
        self.rules = json.dumps({"hookSpecificOutput": {"additionalContext": "# the rules\nbe kind\n"}})

    def __call__(self, argv, *, timeout, cwd=None, env=None, **kw):
        self.calls.append(list(argv))
        name = Path(argv[0]).name
        self.envs[name] = dict(env or {})
        if name in self.slow:
            raise subprocess.TimeoutExpired(argv, timeout)
        if name in self.garbage:
            return subprocess.CompletedProcess(argv, 0, f"\x00<html>{SECRET}</html>\n", SECRET)
        code, out, err = self.answer(name, list(argv), env or {})
        return subprocess.CompletedProcess(argv, code, out, err)

    def answer(self, name, argv, env):
        if name == "sh":
            return self.preflight
        if name == "loginctl":
            return (0, self.linger + "\n", "") if self.linger in ("yes", "no") else (1, "", "not logged in or lingering")
        if name == "systemctl":
            return self.manager, "", "" if self.manager == 0 else "Failed to connect to bus: No medium found\n"
        if name == "gh" and argv[1:] == LIST:
            if self.reads is None:
                raise subprocess.TimeoutExpired(argv, 1)
            return self.reads
        if name == "gh" and argv[1:2] == ["api"] and argv[2].startswith("repos/"):
            assert argv[3:] == ["--jq", ".full_name"] and env["GH_HOST"] == "github.com", argv
            slug = argv[2].removeprefix("repos/")
            got = self.hidden.get(slug, (0, f"{slug}\n", ""))
            if got is None:
                raise subprocess.TimeoutExpired(argv, 1)
            return got
        if name == "gh" and argv[1:] == ["api", "-i", "user"]:
            assert env["GH_HOST"] == "github.com"
            if self.user is None:
                raise subprocess.TimeoutExpired(argv, 1)
            return self.user
        if name == "gh" and env.get("GH_TOKEN") and self.gh_env:
            return self.gh_env
        if name == "gh":
            assert argv[1:] == ["api", "-i", "rate_limit"] and env["GH_HOST"] == "github.com", argv
            return self.gh
        if name == "claude" and argv[1:] == ["auth", "status"]:
            return self.claude
        if name == "git" and "--get-urlmatch" in argv:
            return (0, "!/usr/bin/gh auth git-credential\n" if self.helper is True else f"{self.helper}\n",
                    "") if self.helper else (1, "", "")
        if name == "git":
            return (0, "Ada\n", "") if self.identity else (1, "", "")
        if name == "bash" and argv[1] == "-lc":
            return 0, "".join(f"set:{n}\n" for n in argv[4:] if self.topic), ""
        if name == "bash":
            return 0, self.rules, ""
        if name == "python3":
            if "--apply" in argv:
                self.installed = self.apply_code == 0
                return self.apply_code, "done\n", "" if self.installed else f"401 for https://x/y?key={SECRET}\n"
            return self.plan_code, "nothing to do\n" if self.installed else f"plan only {SECRET}\n", SECRET
        raise AssertionError(f"a call the test does not know: {argv}")


class Scheduler(schedule.System):
    """A user scheduler in memory."""
    label = "fake"

    def __init__(self):
        self.tasks: dict[str, object] = {}

    def where(self, name):
        return f"timers/{name}"

    def wanted(self, s, python):
        return s.describe()

    def current(self, name):
        return self.tasks.get(name)

    def same(self, have, want):
        return have == want

    def write(self, s, want):
        self.tasks[s.name] = want
        return ""

    def delete(self, name):
        self.tasks.pop(name, None)
        return ""


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """The remotes, made once: each test works on a copy."""
    top = tmp_path_factory.mktemp("launch")
    with pytest.MonkeyPatch.context() as mp:
        for k, v in GIT_ENV.items():
            mp.setenv(k, v)
        for name in ("reg", "lab", "engine", "other"):
            _remote(top, name)
    return top


@pytest.fixture
def box(tmp_path, monkeypatch, brain_home, made):
    """box1, a Linux server right after stage 1: the registry cloned in its repos root, its recipe declared, nothing
    else done; its programs faked, git's clones real."""
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    remotes = tmp_path / "remotes"
    shutil.copytree(made, remotes, ignore=shutil.ignore_patterns("*-work"))
    repos = tmp_path / "repos"
    repos.mkdir()
    run_git(repos, "clone", "-q", (remotes / "reg.git").as_posix(), "reg")
    (repos / "reg" / "projects.yaml").write_text(REGISTRY, encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(repos / "reg" / "projects.yaml"))
    monkeypatch.setenv("BRAIN_MACHINE", "box1")
    tools, sched = Tools(), Scheduler()
    home = tmp_path / "home"
    for d in (home, tmp_path / "systemd", tmp_path / "linger"):
        d.mkdir()
    monkeypatch.setattr(launch, "SYSTEMD", tmp_path / "systemd")
    monkeypatch.setattr(launch, "LINGER", tmp_path / "linger")
    monkeypatch.setattr(launch, "login_file", lambda: home / ".profile")
    monkeypatch.setattr(launch, "_now", lambda: datetime(2026, 12, 20, tzinfo=timezone.utc))
    monkeypatch.setattr(launch.Ctx, "which", lambda self, n: None if n in self.env.get("LACKS", "").split() else f"/usr/bin/{n}")
    monkeypatch.setattr(schedule, "system", lambda *a, **k: sched)
    monkeypatch.setattr(machine, "anchor", lambda: ("a" * 64, "/etc/machine-id"))   # a bare container has no machine-id
    monkeypatch.setattr("brain.probe._remote_claude", lambda version=None: None)   # it reads the tester's own ~/.claude
    return {"tmp": tmp_path, "repos": repos, "remotes": remotes, "tools": tools, "sched": sched, "home": brain_home,
            "monkeypatch": monkeypatch}


def declare(box, entry: dict | None) -> None:
    hosts = {"box1": {"repos_root": box["repos"].as_posix(), **entry}} if entry is not None else {"box2": {}}
    _config(box["tmp"], box["monkeypatch"], hosts)


def ctx(box, entry=RECIPE, *, platform="linux", **env) -> launch.Ctx:
    declare(box, entry)
    env = {"PATH": "/usr/bin", "USER": "ada", **env}
    return launch.context(None, run=box["tools"], env=env, platform=platform)


def run_as(box, uid: int) -> None:
    """brain launch run by the account ``uid`` (0: root), whichever one runs the tests."""
    box["monkeypatch"].setattr(os, "geteuid", lambda: uid, raising=False)


def by_name(steps) -> dict[str, launch.Step]:
    return {s.name: s for s in steps}


def plugin_installed(box) -> Path:
    """The core plugin as Claude Code records it, the engine's own hooks in it."""
    names = config.claude(config.load())
    where = box["tmp"] / "plugin"
    if not where.exists():
        shutil.copytree(HOOKS, where / "hooks")
    f = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "plugins" / "installed_plugins.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"version": 2, "plugins": {
        f"{names['plugin']}@{names['marketplace']}": [{"scope": "user", "installPath": str(where)}]}}), encoding="utf-8")
    return where


def claude_ran(box, until: str | None = None, at: Path | None = None, **more) -> None:
    """Claude Code started once on the machine (it left the file ``at``), and logged in; what `claude auth status`
    printed on 2026-12-23 (2.1.357), its folders taken out, with an account's address in it."""
    f = at or Path(os.environ["CLAUDE_CONFIG_DIR"]) / ".claude.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("{}", encoding="utf-8")
    box["tools"].claude = (0, json.dumps({"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty",
                                          "loginExpiresAt": until, "email": SECRET, "orgName": SECRET, **more}), "")


def gestures_done(box) -> None:
    """Every gesture of the owner's, as they would have done them."""
    t = box["tools"]
    t.linger, t.gh, t.identity, t.helper, t.topic = "yes", (0, TOKEN, ""), True, True, True
    claude_ran(box, "2027-06-01T00:00:00.000Z")
    plugin_installed(box)
    rules = [f for f in config.rules_files(config.load()) if f.is_file()]
    text = rules[0].read_text(encoding="utf-8") if rules else "# the rules\n"
    t.rules = json.dumps({"hookSpecificOutput": {"additionalContext": text}})
    seat.apply(seat.plan("ada-work", make_default=True))


def tree(*roots: Path) -> dict[str, bytes]:
    """Every file under ``roots`` with its bytes, git's own folders left out."""
    return {str(f): f.read_bytes() for r in roots for f in sorted(r.rglob("*")) if f.is_file() and ".git" not in f.parts}


# --- the recipe ---

def test_a_machine_with_no_entry_gets_the_smallest_recipe():
    r = launch.recipe({"hosts": {"box2": {}}}, "box1")
    assert r == launch.Recipe("box1") and not r.declared
    assert r.harnesses == ("claude-code",) and r.schedules and r.projects == () and r.github == ""


def test_the_whole_recipe_reads_and_keeps_a_newer_key_out():
    r = launch.recipe({"hosts": {"box1": {**RECIPE, "profile": {"base": "lite"}, "schedules": False,
                                          "harnesses": ["cursor"], "a_newer_key": 1}}}, "box1")
    assert r.declared and r.profile == {"base": "lite"} and not r.schedules and r.harnesses == ("cursor",)
    assert r.install == (launch.Install("capture-timer", "lab", ("python3", "tools/timer.py"), "^nothing to do$",
                                        ("--apply",), "the lab's hourly reading"),)


@pytest.mark.parametrize("entry, why", [
    ({"projects": "lab"}, "projects: a list of texts"),
    ({"harnesses": []}, "harnesses: one at least"),
    ({"schedules": "no"}, "schedules: true or false"),
    ({"github": SECRET}, "github: login or token"),
    ({"profile": {"base": "huge"}}, "profile: base"),
    ({"item": "a b"}, "item: a work item's id"),
    ({"install": [{**TIMER, "expect": "("}]}, "expect: "),
    ({"install": [{**TIMER, "argv": []}]}, "argv and apply hold a word"),
    ({"install": [{**TIMER, "argv": ["a\nb"]}]}, "control character"),
    ({"install": [TIMER, TIMER]}, "capture-timer is declared twice"),
    ({"install": [{**TIMER, "argv": [*TIMER["argv"], "--apply"]}]}, "argv is the plan, which changes nothing"),
    ([], "an object"),
])
def test_a_recipe_of_another_shape_is_refused(entry, why):
    with pytest.raises(launch.RecipeError) as exc:
        launch.recipe({"hosts": {"box1": entry}}, "box1")
    assert why in str(exc.value) and SECRET not in str(exc.value)


def test_the_schema_closes_the_recipe_and_an_older_reader_keeps_a_newer_key(box):
    declare(box, RECIPE)
    data = config.load().data
    assert schema.validate("config", data, schema.STRICT) == ([], [])
    data["hosts"]["box1"]["seat"] = "x"
    errors, unknown = schema.validate("config", data, schema.READ)
    assert errors == [] and len(unknown) == 1 and "seat" in unknown[0]
    assert schema.validate("config", data, schema.STRICT)[0]
    assert launch.recipe(data, "box1").projects == ("lab",)


def test_config_check_says_a_project_the_machine_cannot_hold(box):
    declare(box, {"projects": ["lab", "gone"], "install": [{**TIMER, "project": "other"}]})
    errors = [e for e in config.check() if "hosts.box1" in e]
    assert any("projects: 'gone' is no project the registry loads" in e for e in errors)
    assert any("install capture-timer: its project 'other' is not one this machine holds" in e for e in errors)
    with pytest.raises(launch.RecipeError):
        launch.context(None, run=box["tools"], env={}, platform="linux")
    declare(box, {"install": [{**TIMER, "project": "home"}]})   # the registry's own project is always held
    assert not [e for e in config.check() if "hosts.box1" in e]


def test_another_machine_s_wrong_recipe_does_not_stop_this_one(box):
    _config(box["tmp"], box["monkeypatch"], {"box1": {"repos_root": box["repos"].as_posix()}, "box10": {"projects": ["gone"]}})
    assert launch.context(None, run=box["tools"], env={}, platform="linux").me == "box1"


# --- the plan of a machine where nothing is done ---

def test_the_plan_names_each_gesture_in_order_with_its_command_and_changes_nothing(box, capsys):
    run_as(box, 1000)
    c = ctx(box)
    machine.identity(c.cfg.data)   # the first sight is stage 1's
    before = tree(box["home"], box["repos"])
    steps = launch.read(c)
    s = by_name(steps)
    mine = [x.name for x in steps if x.who == launch.OWNER and x.state == launch.TODO]
    assert mine == ["linger", "github", "claude", "hooks", "git", "seat:claude-code", "topic"]
    assert s["linger"].commands == ["sudo loginctl enable-linger ada"]
    assert s["github"].commands == [launch.TYPE_TOKEN]
    assert s["seat:claude-code"].commands == ["brain seat set @ACCOUNT --default", "brain seat set @ACCOUNT --default --apply"]
    assert s["topic"].commands[0] == "brain notify setup ntfy" and "BRAIN_NTFY_TOPIC" in s["topic"].line
    assert s["clones"].state == launch.TODO and "lab" in s["clones"].line and "other" not in s["clones"].line
    assert s["schedules"].state == launch.TODO and s["install:capture-timer"].state == launch.WAITS
    assert s["rules"].state == launch.WAITS
    assert tree(box["home"], box["repos"]) == before and box["sched"].tasks == {}
    assert not any("--apply" in call or call[0] == "sudo" for call in box["tools"].calls)
    text = "\n".join(launch.render(c, steps))
    assert "left     to do: 7 of yours, 3 of the brain's, 1 check(s); nothing was changed" in text
    assert "failed" not in text
    assert "record   brain item set wi-box1-launch 'external_blocker=on box1, in their own terminal: (1) linger: sudo" in text


@pytest.mark.parametrize("uid, command", [(1000, "sudo loginctl enable-linger ada"), (0, "loginctl enable-linger ada")])
def test_the_lingering_command_takes_sudo_only_from_an_ordinary_account(box, uid, command):
    run_as(box, uid)
    assert by_name(launch.read(ctx(box)))["linger"].commands == [command]


def test_the_report_is_a_lifecycle_report(box):
    c = ctx(box)
    rep = launch.report(c, launch.read(c), lifecycle.PLAN, lifecycle.stamp())
    assert lifecycle.read(json.loads(json.dumps(rep))) == rep
    assert (rep["brick"], rep["verb"], rep["mode"], rep["machine"]) == ("machine", "install", "plan", "box1")
    assert rep["ok"] and not rep["partial"] and rep["item"] == "wi-box1-launch"
    assert {s["state"] for s in rep["steps"] if s["ok"] is None} <= {"todo", "waits", "unknown"}


# --- the GitHub credential ---

@pytest.mark.parametrize("answer, recipe, state, says", [
    ((4, "", NO_LOGIN), "token", "todo", "no GitHub login here"),
    ((0, ACCOUNT, ""), "token", "todo", "reaches the whole account"),
    ((0, NO_EXPIRY, ""), "token", "todo", "has no expiry"),
    ((0, TOKEN, ""), "token", "done", "a limited token, until 2027-02-01"),
    ((0, ACCOUNT, ""), "login", "done", "the account's login"),
    ((0, ACCOUNT, ""), None, "todo", "reaches the whole account"),
    ((1, ACCOUNT.replace("200 OK", "401 Unauthorized"), "gh: Bad credentials (HTTP 401)"), "token", "todo", "expired or revoked"),
    ((1, "", "error connecting to api.github.com"), "token", "unknown", "did not say"),
    ((0, f"{SECRET}\n\n", SECRET), "token", "unknown", "did not say"),
])
def test_the_login_is_read_from_what_github_answers(box, answer, recipe, state, says):
    box["tools"].gh, box["tools"].helper = answer, True
    s = launch._github(ctx(box, {"github": recipe} if recipe else {}))
    assert s.state == state and says in s.line, s.line


def test_a_token_near_its_end_is_said(box):
    box["tools"].gh, box["tools"].helper = (0, TOKEN.replace("2027-02-01", "2026-12-25"), ""), True
    s = launch._github(ctx(box))
    assert s.state == "done" and "(5 day(s) left: make the next one)" in s.line


NOBODY = (1, NO_EXPIRY.replace("200 OK", "401 Unauthorized"), "gh: Requires authentication (HTTP 401)\n")


@pytest.mark.parametrize("entry, platform, helper", [
    ({"github": "login"}, "linux", True), ({}, "win32", "manager"), ({}, "darwin", "osxkeychain"), (RECIPE, "linux", True)])
def test_an_answer_given_to_nobody_is_no_login(box, entry, platform, helper):
    """gh, whose keyring does not read, asks without a login: rate_limit answers 200 to anybody, with neither scopes nor
    an expiry. Where any login passes, the step said done; the clones would have failed."""
    on_github(box)
    t = box["tools"]
    t.gh, t.helper, t.user = (0, NO_EXPIRY, ""), helper, NOBODY
    c = ctx(box, entry, platform=platform)
    s = launch._github(c)
    assert s.state == "todo" and "keyring" in s.line and "a limited token" not in s.line, s.line
    assert s.commands and not c.logged


@pytest.mark.parametrize("user, state, clones", [
    ((0, NO_EXPIRY, ""), "done", True),                                                    # a token with no expiry
    ((1, NO_EXPIRY.replace("200 OK", "403 Forbidden"), "gh: (HTTP 403)"), "done", True),   # an app's token: somebody
    # the hour's anonymous requests are spent: nobody is refused so too
    ((1, NO_EXPIRY.replace("200 OK", "403 Forbidden").replace("\n\n", "\nX-Ratelimit-Remaining: 0\n\n", 1),
      "gh: API rate limit exceeded (HTTP 403)"), "unknown", False),
    ((1, NO_EXPIRY.replace("200 OK", "502 Bad Gateway"), "gh: (HTTP 502)"), "unknown", False),
    (None, "unknown", False)], ids=["token", "app", "spent", "502", "slow"])
def test_who_the_login_is_when_nothing_else_says_it(box, user, state, clones):
    t = box["tools"]
    t.gh, t.helper, t.user = (0, NO_EXPIRY, ""), True, user
    c = ctx(box, {"github": "login"})
    s = launch._github(c)
    assert (s.state, c.logged) == (state, clones), s.line


@pytest.mark.parametrize("answer", [ACCOUNT, TOKEN], ids=["account", "token"])
def test_a_login_with_scopes_or_an_expiry_is_not_asked_who_it_is(box, answer):
    box["tools"].gh, box["tools"].helper = (0, answer, ""), True
    launch._github(ctx(box))
    assert ["/usr/bin/gh", "api", "-i", "user"] not in box["tools"].calls


@pytest.mark.parametrize("helper", [False, "store", "cache", "manager"])
def test_git_not_using_the_login_is_the_one_command_left(box, helper):
    """Another helper (store, cache) holds nothing of gh's: the clones would fail."""
    box["tools"].gh, box["tools"].helper = (0, TOKEN, ""), helper
    s = launch._github(ctx(box))
    assert s.state == "todo" and s.commands == ["gh auth setup-git"]


def test_the_system_s_helper_serves_the_owner_s_pc(box):
    box["tools"].gh, box["tools"].helper = (0, ACCOUNT, ""), "manager"
    assert launch._github(ctx(box, {"github": "login"}, platform="win32")).state == "done"


def test_asking_gh_leaves_nothing_in_the_home(box):
    """gh writes a device id in its state folder at its first run: a folder of the plan's own, gone after it."""
    launch._github(ctx(box))
    env = box["tools"].envs["gh"]
    assert env["GH_TELEMETRY"] == "0" and not Path(env["XDG_STATE_HOME"]).exists()


# --- what the login reaches, off the owner's own PCs ---

def on_github(box) -> None:
    """The registry on GitHub: the machine's repos are ada/reg, ada/lab and ada/engine."""
    run_git(box["repos"] / "reg", "remote", "set-url", "origin", "https://github.com/ada/reg.git")


def hooked(box) -> None:
    """The registry's checkout with its pre-push hook: the clones alone are left."""
    from brain import prepush
    prepush.apply(prepush.plan(box["repos"] / "reg"))


MINE = ("Ada/Reg", "ada/lab")                 # the machine's own, as GitHub may write their names
OTHERS = (*MINE, "ada/hidden-one", "ada/hidden-two")


def kind(value) -> str | None:
    """A short name for one of GitHub's answers in a test's id."""
    return {ACCOUNT: "account", TOKEN: "token", NO_EXPIRY: "no-expiry"}.get(value) if isinstance(value, str) else None


@pytest.mark.parametrize("answer, reads, state, says", [
    (ACCOUNT, listed(*OTHERS), "todo", ["reaches the whole account"]),
    (NO_EXPIRY, listed(*MINE), "todo", ["the token here has no expiry"]),
    (TOKEN, listed(*OTHERS), "todo", ["reads 2 private repo(s) that are not this machine's", "cutting its list"]),
    (NO_EXPIRY, listed(*OTHERS), "todo", ["reads 2 private repo(s)", "has no expiry"]),    # one gesture for the two
    (TOKEN, listed(*["ada/x"] * 100), "todo", ["reads 100 or more private repo(s)"]),
    (TOKEN, listed(*["ada/lab"] * 100), "unknown", ["only the first 100"]),     # a full page: there may be more
    (TOKEN, listed(*MINE), "done", ["a limited token, until 2027-02-01", "no other private repo"]),
    (TOKEN, listed(), "done", ["a limited token, until 2027-02-01"]),
    (TOKEN, (0, "", ""), "unknown", ["did not say which private repos"]),       # no list at all is not an empty one
    (TOKEN, (0, "3\nada/lab\n", ""), "unknown", ["did not say which private repos"]),        # an answer cut short
    (TOKEN, (1, "", "gh: Server Error (HTTP 502)"), "unknown", ["did not say which private repos", "exit 1"]),
    (TOKEN, (0, f"1\n{SECRET} <html>\n", SECRET), "unknown", ["did not say which private repos"]),
    (TOKEN, None, "unknown", ["did not answer"]),
    (NO_EXPIRY, None, "todo", ["has no expiry", "did not answer"]),       # what is known is still a gesture
], ids=kind)
def test_a_login_wider_than_the_machine_s_repos_is_a_gesture_left(box, answer, reads, state, says):
    on_github(box)
    box["tools"].gh, box["tools"].helper, box["tools"].reads = (0, answer, ""), True, reads
    for entry in (RECIPE, {"projects": ["lab"]}):               # a token asked for, then a server that says nothing
        s = launch._github(ctx(box, entry))
        assert s.state == state and all(text in s.line for text in says), s.line
        assert "hidden" not in s.line and SECRET not in s.line      # how many, never which
        assert state != "todo" or s.commands == [launch.TYPE_TOKEN]


NOT_FOUND = (1, '{"message":"Not Found","status":"404"}', "gh: Not Found (HTTP 404)\n")   # what gh 2.106.1 printed


@pytest.mark.parametrize("answer, reads, hidden, state, says, silent", [
    # a private repo of the machine's that the token does not read: named, it is the machine's own
    (TOKEN, listed("ada/reg"), {"ada/lab": NOT_FOUND}, "todo", ["does not read ada/lab (", "adding it to its list"], ["cutting"]),
    (TOKEN, listed(), {"ada/reg": NOT_FOUND, "ada/lab": NOT_FOUND}, "todo", ["does not read ada/reg, ada/lab ("], []),
    # one gesture for all that is wrong
    (TOKEN, listed("ada/reg", "ada/hidden"), {"ada/lab": NOT_FOUND}, "todo",
     ["reads 1 private repo(s) that are not", "does not read ada/lab", "correcting its list"], ["cutting", "adding"]),
    (NO_EXPIRY, listed("ada/reg"), {"ada/lab": NOT_FOUND}, "todo", ["does not read ada/lab", "has no expiry"], ["is enough"]),
    # the engine is public: not in the list, and read by any login
    (TOKEN, listed(*MINE), {}, "done", ["no other private repo"], ["does not read"]),
    # renamed on GitHub: the checkout's remote has the old name, the list the new one
    (TOKEN, listed("ada/reg", "ada/laboratory"), {"ada/lab": (0, "ada/Laboratory\n", "")}, "done", ["no other private repo"], []),
    # what GitHub does not say is never taken for read, nor for missing
    (TOKEN, listed("ada/reg"), {"ada/lab": (1, "", "gh: Server Error (HTTP 502)")}, "unknown",
     ["did not say whether the token reads ada/lab"], ["does not read"]),
    (TOKEN, listed("ada/reg"), {"ada/lab": None}, "unknown", ["did not say whether the token reads ada/lab"], []),
    (TOKEN, listed("ada/reg"), {"ada/lab": (0, f"{SECRET} <html>\n", SECRET)}, "unknown", ["did not say whether"], []),
    # renamed there, maybe: a repo that GitHub does not answer for may be any one of the list
    (TOKEN, listed("ada/reg", "ada/hidden"), {"ada/lab": (1, "", "gh: Server Error (HTTP 502)")}, "unknown",
     ["did not say whether the token reads ada/lab"], ["not this machine's"]),
    (TOKEN, listed("ada/reg", *(f"ada/hidden-{n}" for n in range(3))), {"ada/lab": None}, "todo",
     ["reads 1 or more private repo(s)", "did not say whether"], []),
    # an answer that is no answer (an organisation's 403) hides neither what comes before it nor what comes after
    (TOKEN, listed("ada/x"), {"ada/reg": (1, "", "gh: Forbidden (HTTP 403)"), "ada/lab": NOT_FOUND}, "todo",
     ["does not read ada/lab (", "did not say whether the token reads ada/reg"], []),
    (TOKEN, listed(), {"ada/reg": NOT_FOUND, "ada/lab": None}, "todo",
     ["does not read ada/reg (", "did not say whether the token reads ada/lab, ada/engine"], []),
    (TOKEN, listed("ada/register"), {"ada/reg": (0, "ada/register\n", ""), "ada/lab": None}, "unknown", ["ada/lab"], ["not this"]),
], ids=lambda v: kind(v) if isinstance(v, str) else "")
def test_a_token_that_does_not_read_the_machine_s_own_repo_is_a_gesture_left(box, answer, reads, hidden, state, says, silent):
    on_github(box)
    t = box["tools"]
    t.gh, t.helper, t.reads, t.hidden = (0, answer, ""), True, reads, hidden
    s = launch._github(ctx(box))
    assert s.state == state and all(text in s.line for text in says), s.line
    assert not any(text in s.line for text in ("ada/hidden", SECRET, *silent)), s.line


@pytest.mark.parametrize("reads, hidden", [(("ada/reg",), ("org/lab",)), ((), ("ada/reg", "org/lab"))])
def test_a_repo_of_another_owner_is_never_said_to_fit_in_the_token_s_list(box, reads, hidden):
    """A fine-grained token covers one owner's repos."""
    on_github(box)
    run_git(box["repos"], "init", "-q", "lab")
    run_git(box["repos"] / "lab", "remote", "add", "origin", "https://github.com/org/lab.git")
    t = box["tools"]
    t.gh, t.helper, t.reads, t.hidden = (0, TOKEN, ""), True, listed(*reads), {h: NOT_FOUND for h in hidden}
    s = launch._github(ctx(box))
    assert s.state == "todo" and "one owner's repos: org/lab" in s.line and "is enough" not in s.line, s.line


def of_two_owners(box) -> None:
    """The machine's repos: ada/reg (the registry), ada/engine, and org/lab."""
    on_github(box)
    run_git(box["repos"], "init", "-q", "lab")
    run_git(box["repos"] / "lab", "remote", "add", "origin", "https://github.com/org/lab.git")


@pytest.mark.parametrize("reads, hidden, says, silent", [
    # made for another owner: nothing of the machine's is in its list, and nothing can be
    (("bob/x",), ("ada/reg", "org/lab"), ["another owner's repos: make one whose resource owner is ada", "org/lab cannot"],
     ["ada/reg cannot", "bob"]),
    (("bob/x",), ("ada/reg",), ["make one whose resource owner is ada"], ["recipe", "bob"]),
    # it reads the project's, not the registry's own, which no recipe can leave out
    (("org/lab",), ("ada/reg",), ["make one whose resource owner is ada"], ["ada/reg cannot"]),
    # the registry is public: the project's owner is the one to make it for
    (("bob/x",), ("org/lab",), ["make one whose resource owner is org"], ["org/lab cannot", "bob"]),
    # a token that reads nothing does not say whose it is
    ((), ("ada/reg",), ["is enough, if its resource owner is ada"], ["another owner's repos:"]),
])
def test_a_token_made_for_the_wrong_owner_is_to_make_again(box, reads, hidden, says, silent):
    """It was said to take the machine's own repos out of its recipe."""
    of_two_owners(box)
    t = box["tools"]
    t.gh, t.helper, t.reads, t.hidden = (0, TOKEN, ""), True, listed(*reads), {h: NOT_FOUND for h in hidden}
    s = launch._github(ctx(box))
    assert s.state == "todo" and all(w in s.line for w in says) and not any(w in s.line for w in silent), s.line


@pytest.mark.parametrize("due, its, reads_mine, owner", [
    (["org", "ada"], "org", True, "ada"),       # the registry's, whatever the token reads
    (["org"], "bob", False, "org"),             # it reads nothing of the machine's
    (["org"], "bob", True, "bob"),              # it does, or it may: a repo of the machine's that has no name
    (["eve", "org"], "org", False, "org"),      # a line of its list is missing
    (["eve", "org"], "", False, "eve")])
def test_the_owner_a_token_is_to_be_made_for(due, its, reads_mine, owner):
    assert launch._due_owner(due, its, "ada", reads_mine) == owner


def test_a_token_that_may_read_a_repo_with_no_name_is_not_said_to_be_another_s(box):
    of_two_owners(box)
    run_git(box["repos"], "init", "-q", "engine")
    run_git(box["repos"] / "engine", "remote", "add", "origin", "git@work-alias:bob/engine.git")
    t = box["tools"]
    t.gh, t.helper, t.reads, t.hidden = (0, TOKEN, ""), True, listed("bob/x"), {"org/lab": NOT_FOUND}
    s = launch._github(ctx(box))
    assert s.state == "todo" and "another owner's repos:" not in s.line and "org/lab cannot be in this one's" in s.line, s.line


def test_the_registry_s_own_repo_comes_first_wherever_the_registry_lists_it(box):
    """Its owner is the one the token is made for."""
    of_two_owners(box)
    home, rest = REGISTRY.split("lab:\n", 1)
    (box["repos"] / "reg" / "projects.yaml").write_text(f"lab:\n{rest}{home}", encoding="utf-8")
    assert launch.github_repos(ctx(box))[0] == ["ada/reg", "org/lab", "ada/engine"]


def test_two_owners_are_never_asked_of_one_token_and_a_repo_without_an_answer_is_said(box):
    of_two_owners(box)
    t = box["tools"]
    t.gh, t.helper, t.reads = (0, TOKEN, ""), True, listed("ada/reg")
    t.hidden = {"org/lab": NOT_FOUND, "ada/engine": (1, "", "gh: Server Error (HTTP 502)")}
    s = launch._github(ctx(box))
    assert "only ada/reg, ada/engine, or else org/lab (a token covers one owner's repos" in s.line, s.line
    assert "org/lab cannot be in this one's list" in s.line and "did not say whether the token reads ada/engine" in s.line


@pytest.mark.parametrize("folder", ["repo", "plain"])
def test_a_project_that_is_nowhere_on_github_is_not_asked_of_the_token(box, folder):
    """A local repo with no remote, or a plain folder: taken for ada/lab, it was a gesture nobody could do."""
    on_github(box)
    if folder == "repo":
        run_git(box["repos"], "init", "-q", "lab")
    else:
        (box["repos"] / "lab").mkdir()
    t = box["tools"]
    t.gh, t.helper, t.reads, t.hidden = (0, TOKEN, ""), True, listed("ada/reg"), {"ada/lab": NOT_FOUND}
    c = ctx(box)
    assert launch.github_repos(c) == (["ada/reg", "ada/engine"], 1)
    s = launch._github(c)
    assert s.state == "done" and "ada/lab" not in s.line, s.line


def test_a_repo_missing_is_named_beside_one_that_cannot_be(box):
    on_github(box)
    run_git(box["repos"], "init", "-q", "lab")
    run_git(box["repos"] / "lab", "remote", "add", "origin", "git@work-alias:ada/lab.git")
    t = box["tools"]
    t.gh, t.helper, t.reads, t.hidden = (0, TOKEN, ""), True, listed("ada/may-be"), {"ada/reg": NOT_FOUND}
    s = launch._github(ctx(box))
    assert s.state == "todo" and "does not read ada/reg" in s.line, s.line


def test_the_machine_s_repos_are_asked_by_name_only_when_the_list_lacks_them(box):
    on_github(box)
    box["tools"].gh, box["tools"].helper, box["tools"].reads = (0, TOKEN, ""), True, listed(*MINE, "ada/engine")
    assert launch._github(ctx(box)).state == "done"
    assert not [c for c in box["tools"].calls if c[-1] == ".full_name"]


@pytest.mark.parametrize("entry, platform, helper, says", [
    ({"github": "login"}, "linux", True, "the account's login"),
    ({}, "win32", "manager", "the account's login"),
    ({}, "darwin", "osxkeychain", "hosts.box1.github does not say which"),
])
def test_the_owner_s_own_pc_keeps_the_account_s_login(box, entry, platform, helper, says):
    on_github(box)
    box["tools"].gh, box["tools"].helper, box["tools"].reads = (0, ACCOUNT, ""), helper, listed(*OTHERS)
    s = launch._github(ctx(box, entry, platform=platform))
    assert s.state == "done" and says in s.line, s.line
    assert not [call for call in box["tools"].calls if call[1:] == LIST]    # nothing to compare


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_a_token_asked_for_is_due_on_every_system(box, platform):
    box["tools"].gh, box["tools"].helper = (0, ACCOUNT, ""), True
    s = launch._github(ctx(box, {"github": "token"}, platform=platform))
    assert s.state == "todo" and "reaches the whole account" in s.line


def test_the_login_of_a_variable_does_not_hide_the_one_gh_holds(box):
    """gh takes GH_TOKEN first; a timer, whose environment has none, takes the login gh holds. Both are read."""
    on_github(box)
    hooked(box)
    t = box["tools"]
    t.helper, t.reads = True, listed(*MINE)
    good, wide, dead, none = (0, TOKEN, ""), (0, ACCOUNT, ""), (1, "", "gh: Bad credentials (HTTP 401)"), (4, "", NO_LOGIN)
    drop, paste = "unset GH_TOKEN", launch.TYPE_TOKEN       # the paste leaves the variable where it is: no gesture for it
    for held, given, state, says, commands, clones in (
            (wide, good, "todo", "the login here reaches the whole account", [paste], "todo"),
            (good, wide, "todo", "the login of GH_TOKEN, set in this shell", [drop], "todo"),
            (good, dead, "todo", "refuses the login of GH_TOKEN", [drop], "waits"),        # git takes GH_TOKEN first
            (dead, good, "todo", "refuses the login here", [paste], "todo"),
            (none, wide, "todo", "take GH_TOKEN out", [drop, paste], "todo"),
            (good, good, "done", "a limited token", [], "todo"),
            (none, good, "done", "a limited token", [], "todo")):                          # a container's
        t.gh, t.gh_env = held, given
        c = ctx(box, GH_TOKEN=SECRET, GH_HOST="git.example.com")
        s = launch._github(c)
        assert s.state == state and says in s.line and s.commands == commands, s.line
        assert SECRET not in s.line and launch._clones(c).state == clones


def test_gh_stores_no_login_while_a_variable_is_set(box):
    """gh auth login is refused then: the variables go first, both of them. The paste line takes them out itself."""
    t = box["tools"]
    t.gh, t.gh_env, t.helper = (0, ACCOUNT, ""), (0, TOKEN, ""), True
    login = ["gh auth login", "gh auth setup-git"]
    s = launch._github(ctx(box, {"github": "token"}, platform="win32", GH_TOKEN=SECRET))
    assert s.state == "todo" and s.commands == ["Remove-Item Env:GH_TOKEN", *login], s.line
    t.gh = (1, "", "gh: Bad credentials (HTTP 401)")
    s = launch._github(ctx(box, {"github": "login"}, GH_TOKEN=SECRET, GITHUB_TOKEN=SECRET))
    assert s.state == "todo" and s.commands == ["unset GH_TOKEN", "unset GITHUB_TOKEN", *login], s.line


def test_with_no_registry_the_brain_s_own_repo_is_the_machine_s(box):
    from brain import projectclone
    on_github(box)
    box["tools"].gh, box["tools"].helper, box["tools"].reads = (0, TOKEN, ""), True, listed("ada/reg")
    c = ctx(box)
    root = projectclone.plan(c.root, cfg_data=c.cfg.data).root
    c.root = box["repos"] / "reg"
    box["monkeypatch"].setattr(projectclone, "plan", lambda *a, **k: projectclone.Plan("box1", root, None))
    assert launch.github_repos(c) == (["ada/reg"], 0) and launch._github(c).state == "done"

    def refuses(*a, **k):
        raise projectclone.RootError("no repos root")
    box["monkeypatch"].setattr(projectclone, "plan", refuses)
    assert launch.github_repos(c) == (["ada/reg"], 1)       # lab, which nothing names


@pytest.mark.parametrize("origin", [
    "https://github.com/ada/reg.git", "https://www.github.com/ada/reg", "git@github.com:ada/reg.git",
    "ssh://git@github.com/ada/reg.git", "ssh://git@ssh.github.com:443/ada/reg.git"])
def test_the_machine_s_repos_are_known_from_any_form_of_remote(box, origin):
    run_git(box["repos"] / "reg", "remote", "set-url", "origin", origin)
    assert launch.github_repos(ctx(box)) == (["ada/reg", "ada/lab", "ada/engine"], 0)


def test_a_checkout_s_own_remote_says_which_repo_it_is(box):
    """A folder's name is not always its repo's: a renamed repo, another organisation's."""
    on_github(box)
    run_git(box["repos"], "init", "-q", "lab")
    run_git(box["repos"] / "lab", "remote", "add", "origin", "https://github.com/org/lab-two.git")
    box["tools"].gh, box["tools"].helper, box["tools"].reads = (0, TOKEN, ""), True, listed("ada/reg", "org/lab-two")
    c = ctx(box)
    assert launch.github_repos(c) == (["ada/reg", "org/lab-two", "ada/engine"], 0)
    assert launch._github(c).state == "done"


def test_a_repo_that_cannot_be_named_may_be_any_of_the_token_s(box):
    """A remote that is an ssh alias, or on another host: the token is not said to read others for it, nor done."""
    on_github(box)
    run_git(box["repos"], "init", "-q", "lab")
    run_git(box["repos"] / "lab", "remote", "add", "origin", "git@work-alias:ada/lab.git")
    box["tools"].gh, box["tools"].helper = (0, TOKEN, ""), True
    for names, state, says in ((("ada/reg", "ada/lab"), "unknown", "reads 1 private repo(s) that may be this machine's"),
                               (("ada/reg", "ada/lab", "ada/hidden"), "todo", "reads 1 or more private repo(s) that are not"),
                               (("ada/reg",), "done", "no other private repo")):
        box["tools"].reads = listed(*names)
        s = launch._github(ctx(box))
        assert s.state == state and says in s.line and "hidden" not in s.line, s.line
    assert launch.github_repos(ctx(box)) == (["ada/reg", "ada/engine"], 1)


def test_a_login_to_do_is_said_before_one_not_known(box):
    """The login gh holds is too wide, the variable's token does not answer (then the other way round): the one with a
    gesture is said, whichever comes first."""
    t = box["tools"]
    down = (1, "", "error connecting to api.github.com")
    t.helper = True
    for held, variable in (((0, ACCOUNT, ""), down), (down, (0, ACCOUNT, ""))):
        t.gh, t.gh_env = held, variable
        s = launch._github(ctx(box, GH_TOKEN=SECRET))
        assert s.state == "todo" and "reaches the whole account" in s.line, s.line


def test_a_list_with_a_failing_exit_code_is_no_list(box):
    """Even whole: gh prints the pages it had before the one that failed."""
    on_github(box)
    t = box["tools"]
    t.gh, t.helper, t.reads = (0, TOKEN, ""), True, (1, listed(*MINE)[1], "")
    s = launch._github(ctx(box))
    assert s.state == "unknown" and "did not say which private repos" in s.line


def test_a_linux_pc_that_says_nothing_is_told_how_to_say_it_is_the_owner_s(box):
    box["tools"].gh, box["tools"].helper = (0, ACCOUNT, ""), True
    assert "hosts.box1.github: login" in launch._github(ctx(box, {})).line
    assert "hosts.box1.github: login" not in launch._github(ctx(box, {"github": "token"})).line


def test_colours_forced_on_the_machine_do_not_hide_an_account_s_login(box):
    """CLICOLOR_FORCE paints the names of gh's headers."""
    painted = ACCOUNT.replace("X-Oauth-Scopes", "\x1b[1;34mX-Oauth-Scopes\x1b[m")
    box["tools"].gh, box["tools"].helper = (0, painted, ""), True
    s = launch._github(ctx(box))
    assert s.state == "todo" and "reaches the whole account" in s.line


# --- the line of the token, run in a real bash ---

# a gh of the test's: it says how it was called and what it was given; shell words alone, no other program
GH = r"""#!/bin/sh
[ "$GH_HOST" = github.com ] || echo "asked of $GH_HOST" >> "$CALLS"
[ -z "$GH_TOKEN$GITHUB_TOKEN" ] || echo "a token in the environment" >> "$CALLS"
case "$*" in
    "auth login --with-token") IFS= read -r given; printf 'login [%s]\n' "$given" >> "$CALLS"; exit "$REFUSED" ;;
    "auth setup-git") echo setup-git >> "$CALLS" ;;
    "api -i user") while IFS= read -r row; do printf '%s\n' "$row"; done < "$ANSWER" ;;
    *) echo "gh $*" >> "$CALLS" ;;
esac
"""
# GitHub names the scopes' header in every answer, in the list a browser may read
EXPOSED = "Access-Control-Expose-Headers: ETag, Link, X-OAuth-Scopes, X-Accepted-OAuth-Scopes\nCache-Control:"


class Terminal:
    """bash with that gh alone on its PATH, a home and a gh folder of the test's: no real login is within reach."""

    def __init__(self, bash: str, top: Path):
        self.bash, self.top = bash, top
        (top / "bin").mkdir()
        for name, text in (("gh", GH), ("stty", "#!/bin/sh\n")):        # stty: no terminal here but the pty's
            (top / "bin" / name).write_text(text, encoding="utf-8", newline="\n")
            (top / "bin" / name).chmod(0o755)
        self.env = {"PATH": str(top / "bin"), "HOME": str(top), "GH_CONFIG_DIR": str(top / "gh"), "REFUSED": "0",
                    "CALLS": (top / "calls").as_posix(), "ANSWER": (top / "answer").as_posix(),
                    "GH_TOKEN": "made_up", "GITHUB_TOKEN": "made_up", "GH_HOST": "git.example.com",   # the shell's own
                    **{k: v for k, v in os.environ.items() if k.upper() == "SYSTEMROOT"}}
        self.answers(TOKEN)

    def answers(self, text: str) -> None:
        (self.top / "answer").write_text(text.replace("Cache-Control:", EXPOSED), encoding="utf-8", newline="\n")

    def paste(self, *lines: str, then: str = "", **more) -> subprocess.CompletedProcess:
        p = subprocess.run([self.bash, "-c", launch.TYPE_TOKEN + then], input="".join(f"{w}\n" for w in lines).encode(),
                           capture_output=True, timeout=60, env={**self.env, **more})   # bytes: Windows adds no \r to them
        return subprocess.CompletedProcess(p.args, p.returncode, p.stdout.decode(), p.stderr.decode())

    def calls(self) -> list[str]:
        f = self.top / "calls"
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []


@pytest.fixture
def terminal(tmp_path):
    if not _bash():
        pytest.skip("no bash")
    return Terminal(_bash(), tmp_path)


@pytest.mark.parametrize("lines", [
    [SECRET],
    ["", SECRET],                                           # Enter with no paste, or a paste that starts with a new line
    ["", "   ", "ghp_made_up", "github_pat", SECRET],       # a classic token, a paste cut short
])
def test_the_line_asks_until_it_gets_a_limited_token_and_shows_nothing_of_it(terminal, lines):
    """gh, given an empty token, opens its browser login, which reaches every repo of the account."""
    p = terminal.paste(*lines)
    assert terminal.calls() == [f"login [{SECRET}]", "setup-git"]
    assert p.stdout.count("GitHub token") == len(lines) and "login: a fine-grained token" in p.stdout
    assert "made_up" not in p.stdout + p.stderr


def test_the_line_left_with_no_token_starts_no_login(terminal):
    p = terminal.paste("", "ghp_made_up", T=SECRET)         # a T the shell already holds is no paste
    assert terminal.calls() == [] and p.returncode != 0 and "login:" not in p.stdout


@pytest.mark.parametrize("lines", [[SECRET], ["ghp_made_up"]], ids=["pasted", "left"])
def test_the_line_leaves_nothing_in_the_shell_and_does_not_end_it(terminal, lines):
    p = terminal.paste(*lines, then='; echo "after [$T] $GH_HOST"')
    assert p.stdout.endswith("after [] git.example.com\n"), p.stdout


@pytest.mark.parametrize("answer, refused, says", [
    (TOKEN, "0", ["login: a fine-grained token"]),
    (ACCOUNT, "0", ["login: the WHOLE account"]),
    (ACCOUNT, "1", ["not done: see above", "login: the WHOLE account"]),       # refused: the login of before still there
    (TOKEN, "1", ["not done: see above", "login: a fine-grained token"]),
    ("", "0", ["login: not known"]),
    (TOKEN.replace("200 OK", "401 Unauthorized"), "0", ["login: not known"]),
], ids=["token", "account", "refused-account", "refused-token", "no-answer", "nobody"])
def test_the_line_says_which_login_is_in_place(terminal, answer, refused, says):
    terminal.answers(answer)
    p = terminal.paste(SECRET, REFUSED=refused)
    assert p.stdout.splitlines()[-len(says):] == says and p.stdout.count("not done") == int(refused), p.stdout
    assert terminal.calls() == [f"login [{SECRET}]"] + (["setup-git"] if refused == "0" else [])


@pytest.mark.skipif(os.name != "posix", reason="a terminal of the test's own (pty)")
def test_a_terminal_shows_nothing_of_what_is_pasted(terminal):
    """The line pasted in an interactive bash, then a short wrong paste, one longer than the terminal's own buffer (4096
    bytes), and Ctrl-Z (to go and make the token) before the token."""
    import fcntl
    import pty
    import select
    import struct
    import termios
    import time
    (terminal.top / "bin" / "stty").unlink()
    (terminal.top / "bin" / "stty").symlink_to(shutil.which("stty"))
    ours, theirs = pty.openpty()
    fcntl.ioctl(theirs, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 4000, 0, 0))        # the line shown on one row
    p = subprocess.Popen([terminal.bash, "--norc", "--noprofile", "-i"], stdin=theirs, stdout=theirs, stderr=theirs,
                         env={**terminal.env, "PS1": "READY ", "TERM": "dumb"}, start_new_session=True,
                         preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
    asks, shown, end = b"(nothing shows)", b"", time.monotonic() + 40
    try:
        for text, after, times in (                         # what is typed, once this was seen so many times
                (f"{launch.TYPE_TOKEN}\n", b"READY ", 1),
                ("ghp_made_up\n", asks, 2),                 # once in the line itself
                ("a made_up line of a file pasted whole, not a token\n" * 100, asks, 3),
                (f"\x1a{SECRET}\n", asks, 103),
                ("stty -a\n", b"login: a fine-grained token\r\n", 1),
                ("exit\n", b"iexten echo ", 1)):            # the echo is back
            while shown.count(after) < times:
                assert select.select([ours], [], [], max(0, end - time.monotonic()))[0], f"never said: {after!r} {shown!r}"
                shown += os.read(ours, 65536)
            while after == asks and termios.tcgetattr(theirs)[3] & termios.ECHO:
                assert time.monotonic() < end, "what is typed would show"
                time.sleep(0.01)
            os.write(ours, text.encode())
        p.wait(timeout=30)
    finally:
        p.kill()
        os.close(ours)
        os.close(theirs)
    assert b"made_up" not in shown and terminal.calls() == [f"login [{SECRET}]", "setup-git"]


def test_the_token_s_line_is_the_same_wherever_it_is_printed():
    """launch.py, stage 0's script (which runs before any Python of ours) and the page the owner reads."""
    package = Path(__file__).resolve().parents[1]
    for name in ("installer/preflight.sh", "docs/launch.md"):
        lines = (package / name).read_text(encoding="utf-8").splitlines()
        assert [ln.strip() for ln in lines if "| gh auth login" in ln] == [launch.TYPE_TOKEN], name
    # the plan's record line quotes it between apostrophes; an interactive bash reads ! as its history
    assert "'" not in launch.TYPE_TOKEN and "!" not in launch.TYPE_TOKEN


def test_the_token_s_rights_are_the_same_wherever_they_are_said():
    """What the brain writes with it: a push (Contents), a pull request, and the review's status on its head (brain review
    stamp --pr), which GitHub refuses to a token without that right."""
    package = Path(__file__).resolve().parents[1]
    for name in ("installer/start.sh", "installer/preflight.sh", "docs/launch.md"):
        text = " ".join((package / name).read_text(encoding="utf-8").split())
        assert launch.TOKEN_RIGHTS in text, name


def test_no_secret_a_tool_prints_is_ever_shown_or_passed(box):
    """The token is gh's: nothing of what a tool answers in place of its usual text reaches the plan, the report or
    another command, and no command asks gh for it."""
    box["tools"].garbage = {"gh", "loginctl", "sh"}
    c = ctx(box, BRAIN_NTFY_TOPIC=SECRET)
    steps = launch.read(c)
    shown = "\n".join(launch.render(c, steps)) + json.dumps(launch.report(c, steps, "plan", lifecycle.stamp()))
    assert SECRET not in shown
    assert not any(SECRET in " ".join(call) for call in box["tools"].calls)
    assert [call for call in box["tools"].calls if "gh" in call[0]] == [["/usr/bin/gh", "api", "-i", "rate_limit"]]
    assert by_name(steps)["github"].state == launch.UNKNOWN


def test_the_token_s_repos_are_the_recipe_s(box):
    origin = "https://ada:pw" + "@github.com/ada/reg.git"   # a made-up user and password in a remote  # gitleaks:allow
    run_git(box["repos"] / "reg", "remote", "set-url", "origin", origin)
    s = launch._github(ctx(box))
    rights = "Contents, Pull requests and Commit statuses read and write"
    assert f"only ada/reg, ada/lab, ada/engine, {rights}" in s.line and "ada/other" not in s.line and "pw" not in s.line


# --- the Claude login ---

@pytest.mark.parametrize("until, more, state, says", [
    ("2027-06-01T00:00:00.000Z", {}, "done", "logged in, until about 2027-06-01"),
    ("2026-12-25T00:00:00.000Z", {}, "done", "(5 day(s) left: claude auth login renews it)"),
    ("2026-12-19T00:00:00.000Z", {}, "todo", "ended on 2026-12-19"),
    (None, {"authMethod": "api_key"}, "done", "Claude Code is logged in"),
    (SECRET, {}, "done", "Claude Code is logged in"),
    ("2027-06-01T00:00:00", {}, "done", "Claude Code is logged in"),   # no offset: not a time to compare
    (None, {"loggedIn": False}, "todo", "not logged in here"),
    (None, {"loggedIn": "yes"}, "unknown", "did not say whether it is logged in"),
])
def test_the_claude_login_is_read_and_its_account_never_shown(box, until, more, state, says):
    c = ctx(box)
    claude_ran(box, until, **more)
    s = launch._claude(c)
    assert s.state == state and s.line.endswith(says), s.line   # nothing after it: no days left when the end is far
    assert s.commands == (["claude auth login"] if state == "todo" else [])
    assert SECRET not in s.line


@pytest.mark.parametrize("name", [".claude.json", ".claude/.credentials.json"])
def test_a_login_in_claude_code_s_default_places_is_found(box, name):
    """With no $CLAUDE_CONFIG_DIR, its state file is beside ~/.claude and its credentials in it: either one says that it
    ran here."""
    c, user = ctx(box), box["tmp"] / "user"
    box["monkeypatch"].delenv("CLAUDE_CONFIG_DIR")
    box["monkeypatch"].setattr(Path, "home", lambda: user)
    claude_ran(box, "2027-06-01T00:00:00.000Z", user / name)
    assert launch._claude(c).state == "done"


def test_a_claude_that_never_ran_is_not_started_by_the_plan(box):
    """Its first run writes its state file into the home."""
    s = launch._claude(ctx(box))
    assert s.state == "todo" and s.commands == ["claude auth login"]
    assert not [call for call in box["tools"].calls if "claude" in call[0]]


def test_claude_missing_slow_or_answering_something_else(box):
    s = launch._claude(ctx(box, LACKS="claude"))
    assert s.state == "todo" and "install Claude Code" in s.line and s.commands == ["claude auth login"]
    claude_ran(box)
    box["tools"].garbage = {"claude"}
    s = launch._claude(ctx(box))
    assert s.state == "unknown" and SECRET not in s.line
    box["tools"].slow = {"claude"}
    s = launch._claude(ctx(box))
    assert s.state == "unknown" and "did not answer" in s.line


@pytest.mark.parametrize("lacks", ["claude", ""])
def test_the_desktop_app_s_copy_needs_no_login(box, lacks):
    c = ctx(box, LACKS=lacks)
    box["monkeypatch"].setattr("brain.probe._remote_claude", lambda version=None: ("/x/claude", "2.1.357"))
    s = launch._claude(c)
    assert s.state == "skipped" and "bring their own login" in s.line


@pytest.mark.parametrize("platform, state", [("win32", "skipped"), ("linux", "todo")])
def test_the_desktop_app_s_own_copy_counts_on_windows_alone(box, platform, state):
    c = ctx(box, platform=platform, LACKS="claude")
    box["monkeypatch"].setattr("brain.probe._desktop_claude", lambda version=None: ("C:/x/claude.exe", "2.1.357"))
    assert launch._claude(c).state == state


def test_no_claude_login_where_claude_code_does_not_work(box):
    assert launch._claude(ctx(box, {"harnesses": ["cursor"]})).state == "skipped"


# --- the lingering session ---

def test_no_logind_session_reads_systemd_s_own_file(box):
    box["tools"].linger = "?"
    c = ctx(box)
    assert launch._linger(c).state == launch.TODO
    (launch.LINGER / "ada").write_text("", encoding="utf-8")
    assert launch._linger(c).state == launch.DONE


def test_a_shell_without_the_user_s_manager_holds_the_timers(box):
    """Entered by su or sudo -iu: systemd's user manager does not answer, and brain schedule would take the crontab."""
    declare(box, RECIPE)
    gestures_done(box)
    box["tools"].manager = 1
    _, s = run_apply(box)
    assert s["linger"].state == "todo" and "log in as ada" in s["linger"].line
    assert s["schedules"].state == "waits" and s["install:capture-timer"].state == "waits"
    assert box["sched"].tasks == {} and not box["tools"].installed


@pytest.mark.parametrize("entry, platform, lacks, systemd, state", [
    ({"schedules": False}, "linux", "", True, "skipped"),
    ({}, "win32", "", True, "skipped"),
    ({}, "darwin", "", True, "skipped"),
    ({}, "linux", "loginctl", False, "done"),             # a crontab runs without a session
    ({}, "linux", "loginctl crontab", False, "todo"),
])
def test_where_no_lingering_is_needed(box, entry, platform, lacks, systemd, state):
    if not systemd:
        box["monkeypatch"].setattr(launch, "SYSTEMD", box["tmp"] / "none")
    assert launch._linger(ctx(box, entry, platform=platform, LACKS=lacks)).state == state


# --- a tool slow or down ---

@pytest.mark.parametrize("tool, step", [("gh", "github"), ("loginctl", "linger"), ("git", "git"), ("sh", "tools"),
                                        ("bash", "topic")])
def test_a_tool_that_does_not_answer_is_unknown_never_done(box, tool, step):
    if tool == "sh":
        box["monkeypatch"].setattr(launch, "_clone_of_engine", lambda c: Path(launch.__file__).resolve().parents[4])
    box["tools"].slow = {tool}
    s = by_name(launch.read(ctx(box)))[step]
    assert s.state == launch.UNKNOWN and "did not answer" in s.line


def test_stage_0_s_missing_tools_are_named(box):
    box["monkeypatch"].setattr(launch, "_clone_of_engine", lambda c: Path(launch.__file__).resolve().parents[4])
    box["tools"].preflight = (1, "ok       bash\nmissing  pwsh: the installer's language\nmissing  gh (optional): x\n"
                                 "missing  a required tool: the root line\n", "")
    s = launch._tools(ctx(box))
    assert s.state == launch.TODO and s.line.startswith("stage 0: pwsh missing") and s.commands[0].startswith("sh ")


# --- the apply ---

def run_apply(box, entry=RECIPE) -> tuple[launch.Ctx, dict[str, launch.Step]]:
    c = ctx(box, entry)
    return c, by_name(launch.apply(c))


def test_the_apply_settles_the_machine_and_a_second_run_changes_nothing(box):
    declare(box, RECIPE)
    gestures_done(box)
    c, s = run_apply(box)
    assert {n: x.state for n, x in s.items() if x.state not in ("done", "skipped")} == {}
    assert (box["repos"] / "lab" / "README.md").is_file() and (box["repos"] / "engine").is_dir()
    assert not (box["repos"] / "other").exists()
    assert list(box["sched"].tasks) == ["alerts-pass"] and box["tools"].installed
    before, calls = tree(box["home"] / "schedules", box["repos"]), len(box["tools"].calls)
    said = []
    launch.apply(c, said.append)
    assert said == [] and tree(box["home"] / "schedules", box["repos"]) == before
    assert not any("--apply" in call for call in box["tools"].calls[calls:])
    assert "settled  nothing left to do on this machine" in launch.render(c, launch.read(c))


def test_the_gestures_left_hold_only_what_comes_after_them(box):
    """No lingering session, no token: the clones (not GitHub's here) and the schedules are done, the project's timer
    waits; nothing failed, so the run ends well and partial."""
    c, s = run_apply(box)
    assert s["clones"].state == "done" and s["schedules"].state == "done"
    assert s["install:capture-timer"].state == "waits" and not box["tools"].installed
    rep = launch.report(c, list(s.values()), lifecycle.APPLY, lifecycle.stamp())
    assert rep["ok"] and rep["partial"] and lifecycle.exit_code(rep) == 0


def test_github_clones_wait_for_the_login(box):
    run_git(box["repos"] / "reg", "remote", "set-url", "origin", "https://github.com/ada/reg.git")
    before = launch._clones(ctx(box))
    assert before.state == "todo" and "the pre-push hook to write in reg" in before.line and "GitHub login" in before.line
    _, s = run_apply(box)
    assert s["clones"].state == "waits" and not (box["repos"] / "lab").exists()
    assert "after the GitHub login" in s["clones"].line and "hook to write" not in s["clones"].line
    assert hook(box["repos"] / "reg").is_file()        # what is here needs no login: a push to main is refused at once
    assert s["install:capture-timer"].line.startswith("lab's checkout is not here yet")


def test_a_login_that_works_clones_even_when_it_is_wider_than_it_should_be(box):
    """What is left to do about the login does not hold the clones back; git not using it does."""
    on_github(box)
    hooked(box)
    t = box["tools"]
    for answer, reads, helper, github, clones in ((ACCOUNT, listed(), True, "todo", "todo"),
                                                  (TOKEN, listed(*OTHERS), True, "todo", "todo"),
                                                  (TOKEN, None, True, "unknown", "todo"),
                                                  (TOKEN, listed(*MINE), False, "todo", "waits")):
        t.gh, t.reads, t.helper = (0, answer, ""), reads, helper
        c = ctx(box)
        c.states["github"] = launch._github(c)
        assert (c.states["github"].state, launch._clones(c).state) == (github, clones)


def hook(repo: Path, name: str = "pre-push") -> Path:
    return repo / ".git" / "hooks" / name


def test_a_clone_gets_its_pre_push_hook_at_once(box):
    """The engine's clone on a new machine took a push to main until somebody wrote the hook by hand."""
    from brain import prepush
    _, s = run_apply(box)
    assert s["clones"].state == "done", s["clones"].line
    for name in ("reg", "lab", "engine"):
        assert hook(box["repos"] / name).read_text(encoding="utf-8") == prepush.HOOK
    run_git(box["repos"] / "lab", "commit", "-q", "--allow-empty", "-m", "straight to main")
    r = subprocess.run(["git", "-C", str(box["repos"] / "lab"), "push", "-q", "origin", "HEAD:main"], capture_output=True, text=True)
    assert r.returncode != 0 and "refused: a push to main" in r.stderr


def test_a_checkout_without_the_hook_is_to_do_with_its_command(box):
    """A run cut between the clone and its hook, or a clone made by hand: read from the machine, never settled."""
    import shlex
    run_apply(box)
    hook(box["repos"] / "lab").unlink()
    c = ctx(box)
    s = launch._clones(c)
    assert (s.who, s.state) == ("brain", "todo") and "pre-push hook" in s.line and "lab" in s.line and "engine" not in s.line
    words = shlex.split(s.commands[0])
    assert words[:3] == ["brain", "prepush", "install"] and Path(words[-1]) == box["repos"] / "lab"
    assert s.commands[1:] == [s.commands[0] + " --apply"]
    assert not hook(box["repos"] / "lab").exists()     # the plan writes nothing
    assert s.run()[0] == 0 and launch._clones(c).state == "done"


def test_another_pre_push_hook_is_left_and_said(box):
    run_apply(box)
    f = hook(box["repos"] / "lab")
    f.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    s = launch._clones(ctx(box))
    assert s.state == "done" and "lab keeps its own pre-push hook" in s.line
    assert f.read_text(encoding="utf-8") == "#!/bin/sh\nexit 0\n"


@pytest.mark.parametrize("body", [b"#!/bin/sh\n# caf\xe9\n", b"\x7fELF\xff\xfe\x00"])
def test_an_owner_s_hook_that_is_no_text_is_kept_and_the_step_is_done(box, body):
    run_apply(box)
    f = hook(box["repos"] / "lab")
    f.write_bytes(body)
    for _ in range(2):
        c, s = run_apply(box)
        assert s["clones"].state == "done" and "lab keeps its own pre-push hook" in s["clones"].line, s["clones"].line
    assert f.read_bytes() == body


def test_hooks_that_do_not_read_are_said_and_never_written_over(box):
    """No right to read it, a checkout of another user that git refuses: the owner's, whatever is in it."""
    from brain import prepush
    run_apply(box)
    f = hook(box["repos"] / "lab")
    f.write_text("mine\n", encoding="utf-8")
    real = prepush.plan
    box["monkeypatch"].setattr(prepush, "plan", lambda repo: prepush.Plan(str(repo), f.as_posix(), "error", "Permission denied")
                               if Path(repo).name == "lab" else real(repo))
    _, s = run_apply(box)
    assert s["clones"].state == "done" and "lab: its hooks do not read (Permission denied)" in s["clones"].line
    assert "to write" not in s["clones"].line and f.read_text(encoding="utf-8") == "mine\n"


@pytest.mark.parametrize("old", [True, False], ids=["older", "missing"])
def test_a_hook_that_is_a_link_is_said_as_it_is_and_a_dead_one_is_to_do(box, old):
    """git runs nothing for a link that leads nowhere: « keeps its own pre-push hook » and done were said."""
    import shlex
    from brain import prepush
    run_apply(box)
    f, target = hook(box["repos"] / "lab"), box["tmp"] / "dotfiles-pre-push"
    if old:
        target.write_text(prepush.HOOK + "# older\n", encoding="utf-8")
        target.chmod(0o755)
    f.unlink()
    try:
        f.symlink_to(target)
    except OSError:
        pytest.skip("no right to make a link here")
    _, steps = run_apply(box)
    s = steps["clones"]
    assert f"a link to {target}" in s.line and "keeps its own" not in s.line, s.line
    assert f.is_symlink() and target.exists() is old
    if old:
        assert s.state == "done" and "an older hook of the brain's" in s.line, s.line
        return
    assert (s.who, s.state) == ("owner", "todo") and "lab: no hook runs there" in s.line, s.line
    second = hook(box["repos"] / "engine")
    for links in ([f], [f, second]):    # a line for each: PowerShell's rm takes one path
        if second in links:
            second.unlink()
            second.symlink_to(target)
        *out, last = [shlex.split(x) for x in launch._clones(ctx(box)).commands]
        assert [w[0] for w in out] == ["rm"] * len(links) and all(len(w) == 2 for w in out), out
        # the same folder, whatever the spelling: git may write a short Windows name in full
        assert all(Path(w[1]).name == x.name and Path(w[1]).parent.samefile(x.parent) for w, x in zip(out, links))
        assert last[-1] == "--apply" and last.count("--repo") == len(links), last
    f.unlink()          # the lines that are the owner's; the last is the brain's
    second.unlink()
    assert run_apply(box)[1]["clones"].state == "done" and f.is_file() and second.is_file()


@pytest.mark.parametrize("where", ["global", "repo", "off"])
def test_a_hooks_folder_that_is_not_the_checkout_s_own_is_left_to_the_owner(box, where):
    """core.hooksPath: a folder every repo of the owner shares, one in the work tree, or none at all."""
    shared = box["tmp"] / "dotfiles"
    shared.mkdir()
    (shared / "commit-msg").write_text("#!/bin/sh\n", encoding="utf-8")
    if where == "global":
        conf = box["tmp"] / "gitconfig"
        conf.write_text(f"[core]\n\thooksPath = {shared.as_posix()}\n", encoding="utf-8")
        box["monkeypatch"].setenv("GIT_CONFIG_GLOBAL", str(conf))
        named = (shared / "pre-push").as_posix()
    else:
        named = "switched off" if where == "off" else ".githooks/pre-push"
        run_git(box["repos"] / "reg", "config", "core.hooksPath", "/dev/null" if where == "off" else ".githooks")
    for _ in range(2):
        _, s = run_apply(box)
        assert s["clones"].state == "done" and named in s["clones"].line and "core.hooksPath" in s["clones"].line, s["clones"].line
        assert "/dev/null/pre-push" not in s["clones"].line        # no file anybody can write
    assert [f.name for f in shared.iterdir()] == ["commit-msg"] and not (box["repos"] / "reg" / ".githooks").exists()
    assert hook(box["repos"] / "lab").exists() is (where != "global")


def test_a_linked_worktree_s_hook_is_not_written_in_a_checkout_elsewhere(box):
    away = box["tmp"] / "away"
    run_git(box["tmp"], "clone", "-q", (box["remotes"] / "lab.git").as_posix(), "away")
    run_git(away, "worktree", "add", "-q", "--detach", str(box["repos"] / "lab"))
    _, s = run_apply(box)
    assert s["clones"].state == "done" and "away/.git/hooks/pre-push" in s["clones"].line and not hook(away).exists()


def test_a_checkout_declared_by_an_absolute_path_gets_its_hook_too(box):
    away = box["tmp"] / "away" / "other"
    away.parent.mkdir()
    run_git(away.parent, "clone", "-q", (box["remotes"] / "other.git").as_posix(), "other")
    f = box["repos"] / "reg" / "projects.yaml"
    f.write_text(REGISTRY.replace("root: ../other", f"root: {away.as_posix()}"), encoding="utf-8")
    entry = {**RECIPE, "projects": ["lab", "other"]}
    s = launch._clones(ctx(box, entry))
    assert away.as_posix() in s.line and str(away) in s.commands[-1]
    _, s = run_apply(box, entry)
    assert s["clones"].state == "done" and hook(away).is_file()
    hook(away).unlink()
    assert launch._clones(ctx(box, entry)).state == "todo"


def test_an_older_hook_of_the_brain_s_is_written_again(box):
    from brain import prepush
    run_apply(box)
    hook(box["repos"] / "lab").write_text(prepush.HOOK + "# older\n", encoding="utf-8")
    c = ctx(box)
    assert launch._clones(c).state == "todo" and launch._clones(c).run()[0] == 0
    assert hook(box["repos"] / "lab").read_text(encoding="utf-8") == prepush.HOOK


def test_a_hook_that_cannot_be_written_is_a_failure(box):
    from brain import prepush

    def refuses(p):
        raise PermissionError("no")
    box["monkeypatch"].setattr(prepush, "apply", refuses)
    _, s = run_apply(box)
    assert s["clones"].state == "failed" and "PermissionError" in s["clones"].line and (box["repos"] / "lab").is_dir()


def test_the_hook_goes_where_the_clones_went_when_one_fails(box):
    shutil.rmtree(box["remotes"] / "lab.git", ignore_errors=True)
    _, s = run_apply(box)
    assert s["clones"].state == "failed" and hook(box["repos"] / "engine").is_file()


OWN = "# the light setup: written by this brain's own installer"


@pytest.mark.parametrize("case, state", [
    ("lacks", "todo"), ("has", "done"), ("another hook", "done"), ("not the installer's", "done"), ("no installer", "done"),
    ("a short comment", "done"), ("a shared comment", "done"), ("elsewhere", "done")])
def test_the_own_installer_s_checkout_hook_is_the_owner_s_to_put_in_the_engine_s_clone(box, case, state):
    """The brain's own installer writes it, with the settings beside it, for the checkouts that are there when it runs:
    before brain launch makes the engine's clone."""
    from brain import engineclone, update
    run_apply(box)
    script = box["tmp"] / "own" / "install.ps1"
    script.parent.mkdir()
    script.write_text(f"$marker = '{OWN}'\n" if case != "not the installer's" else "exit 0\n", encoding="utf-8")
    engine = box["repos"] / "engine" if case != "elsewhere" else box["tmp"] / "elsewhere"
    box["monkeypatch"].setattr(update, "installer", lambda root=None: None if case == "no installer" else script)
    box["monkeypatch"].setattr(engineclone, "find", lambda root=None, cfg=None: (engine, ""))
    if case == "elsewhere":     # a real checkout, not beside the registry's: the installer does not look there
        run_git(box["tmp"], "init", "-q", "elsewhere")
    comment = "# see above" if case == "a short comment" else OWN
    shared = "# shellcheck disable=SC2016  # any script's"      # in both, and it says nothing of who wrote the hook
    script.write_text(f"{script.read_text(encoding='utf-8')}# see above\n{shared}\n", encoding="utf-8")
    if case == "a shared comment":
        comment = f"# another tool's hook, made by it\n{shared}"
    hook(box["repos"] / "reg", "post-checkout").write_text(f"#!/bin/sh\n{comment}\nexit 0\n", encoding="utf-8")
    if case in ("has", "another hook"):
        hook(engine, "post-checkout").write_text(f"#!/bin/sh\n{OWN if case == 'has' else 'git lfs'}\n", encoding="utf-8")
    s = launch._clones(ctx(box))
    assert s.state == state, s.line
    if state == "todo":
        assert s.who == "owner" and "engine" in s.line and "install.ps1" in s.commands[0]     # quoted on Windows
        assert s.commands[1] == s.commands[0] + " -Apply"


def test_a_missing_repository_fails_its_clone_and_the_rest_goes_on(box):
    shutil.rmtree(box["remotes"] / "lab.git", ignore_errors=True)
    _, s = run_apply(box)
    assert s["clones"].state == "failed" and "lab: git clone failed" in s["clones"].line
    assert (box["repos"] / "engine").is_dir() and s["schedules"].state == "done"
    assert not [p for p in box["repos"].iterdir() if p.name.startswith(".brain-clone-")]


def test_a_run_cut_between_two_steps_is_resumed(box):
    declare(box, RECIPE)
    gestures_done(box)
    real = schedule.install
    box["monkeypatch"].setattr(schedule, "install", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt):
        run_apply(box)
    assert (box["repos"] / "lab").is_dir() and not box["tools"].installed
    assert not launch.report_file().exists()   # no report of a run that did not end
    c = ctx(box)
    left = {s.name: s.state for s in launch.read(c) if s.state not in ("done", "skipped")}
    assert left == {"schedules": "todo", "install:capture-timer": "todo"}   # the clones are not done again
    box["monkeypatch"].setattr(schedule, "install", real)
    _, s = run_apply(box)
    assert {x.state for x in s.values()} <= {"done", "skipped"}


def test_an_install_command_that_fails_is_said(box):
    declare(box, RECIPE)
    gestures_done(box)
    box["tools"].apply_code = 3
    c, s = run_apply(box)
    step = s["install:capture-timer"]
    assert step.state == "failed" and step.rc == 3
    assert "exit 3; python3 tools/timer.py --apply in" in step.line   # how to read why, never what it printed
    rep = launch.report(c, list(s.values()), lifecycle.APPLY, lifecycle.stamp())
    assert not rep["ok"] and lifecycle.exit_code(rep) == 1 and SECRET not in json.dumps(rep)


def test_what_a_project_s_command_prints_is_never_shown(box, capsys):
    declare(box, RECIPE)
    gestures_done(box)
    box["tools"].apply_code = 1
    assert launch.main(None, do=True, ctx=ctx(box)) == 1
    box["tools"].plan_code = 2
    c = ctx(box)
    assert by_name(launch.read(c))["install:capture-timer"].line.startswith("its plan did not run")
    assert launch.main(None, ctx=c) == 1
    said = capsys.readouterr()
    assert SECRET not in said.out + said.err + launch.report_file().read_text(encoding="utf-8")


def test_a_step_that_only_waited_is_never_said_failed(box):
    """Lingering read unknown, then on: the command was not run, so it is still to do."""
    declare(box, RECIPE)
    gestures_done(box)
    box["tools"].slow = {"loginctl"}
    read = launch.read   # loginctl answers at the reading after the apply
    box["monkeypatch"].setattr(launch, "read", lambda c: (box["tools"].slow.clear(), read(c))[1])
    _, s = run_apply(box)
    assert s["schedules"].state == s["install:capture-timer"].state == "todo" and not box["tools"].installed


def test_a_step_that_breaks_takes_nothing_with_it(box):
    declare(box, RECIPE)
    gestures_done(box)
    from brain import projectclone
    box["monkeypatch"].setattr(projectclone, "plan", lambda *a, **k: (_ for _ in ()).throw(RuntimeError(SECRET)))
    steps = by_name(launch.read(ctx(box)))
    assert steps["clones"].state == "unknown" and steps["clones"].line == "could not be read (RuntimeError)"
    assert steps["schedules"].state == "todo" and steps["linger"].state == "done"


def test_a_task_there_and_not_recorded_is_recorded(box):
    """A run cut before brain schedule wrote its record: the task is there, and nothing would watch or remove it."""
    declare(box, RECIPE)
    gestures_done(box)
    run_apply(box)
    schedule.record_file().unlink()
    s = launch._schedules(ctx(box))
    assert s.state == "todo" and s.line == "record alerts-pass"
    run_apply(box)
    assert list(schedule.installed()) == ["alerts-pass"]


def test_a_project_not_held_here_never_stops_the_schedules(box):
    """Its schedules: is a file of a checkout this machine has not: left out, and no task taken for an undeclared one."""
    f = box["repos"] / "reg" / "projects.yaml"
    f.write_text(REGISTRY.replace("  root: ../other\n", "  root: ../other\n  schedules: ops/schedules.yaml\n"), encoding="utf-8")
    declare(box, RECIPE)
    gestures_done(box)
    _, s = run_apply(box)
    assert s["schedules"].state == "done" and list(box["sched"].tasks) == ["alerts-pass"]
    registry = projects.load(None)
    assert schedule.absent(registry) == ["other"]
    record = {"alerts-pass": {"system": "fake"}, "others-task": {"system": "fake"}}
    steps = schedule.plan(schedule.declared(registry), "box1", box["sched"], record=record, unread=["other"])
    assert [x.action for x in steps] == ["same", "note"] and "others-task kept" in steps[1].line


def test_a_project_that_cannot_be_cloned_is_not_settled(box):
    run_git(box["repos"] / "reg", "remote", "remove", "origin")
    c = ctx(box)
    s = launch._clones(c)
    assert s.state == "todo" and "lab (no remote" in s.line     # the registry's own hook is written all the same
    assert s.run()[0] == 0
    s = launch._clones(c)
    assert s.state == "failed" and "lab (no remote" in s.line


def test_the_clones_command_gives_the_step_s_own_plan(box, capsys):
    c = ctx(box, {})
    launch._clones(c).run()     # the registry's own hook
    s = launch._clones(c)
    assert s.state == "done" and s.commands == []
    (box["repos"] / "reg" / "projects.yaml").write_text(
        REGISTRY.replace("  root: .\n", "  root: .\n  repos: [., ../engine]\n"), encoding="utf-8")
    s = launch._clones(ctx(box, {}))
    assert s.commands == ["brain projects clone --project home"] and s.line.endswith(": engine")


def test_a_registry_that_does_not_read_is_refused_with_a_report(box, capsys):
    declare(box, RECIPE)
    (box["repos"] / "reg" / "projects.yaml").write_text("home: {root: .\n<<<<<<< HEAD\n", encoding="utf-8")
    assert launch.main(None, as_json=True) == 2
    assert "projects.yaml does not read" in json.loads(capsys.readouterr().out)["refused"]


def test_two_harnesses_have_one_default_seat(box):
    c = ctx(box, {"harnesses": ["claude-code", "cursor"]})
    first, second = launch._seats(c)
    assert "--default" in first.commands[0] and "--default" not in second.commands[0]


@pytest.mark.parametrize("settings, scope, there", [(None, "user", True), ({"enabledPlugins": {}}, "user", True),
                                                    ("off", "user", False), (None, "project", False)])
def test_a_plugin_turned_off_is_not_installed(box, settings, scope, there):
    c = ctx(box)
    plugin_installed(box)
    names = config.claude(c.cfg)
    key, home = f"{names['plugin']}@{names['marketplace']}", Path(os.environ["CLAUDE_CONFIG_DIR"])
    f = home / "plugins" / "installed_plugins.json"
    f.write_text(f.read_text(encoding="utf-8").replace('"user"', f'"{scope}"'), encoding="utf-8")
    if settings is not None:
        (home / "settings.json").write_text(json.dumps({"enabledPlugins": {key: False}} if settings == "off" else settings),
                                            encoding="utf-8")
    assert (launch.plugin(c) is not None) is there
    assert launch._hooks(c).state == ("done" if there else "todo")


def test_stage_0_s_own_clone_gives_the_installer_s_lines(box):
    c = ctx(box)
    inst = box["tmp"] / "home" / "brain-engine" / "packages" / "brain" / "installer"
    inst.mkdir(parents=True)
    for n in ("install.ps1", "preflight.sh"):
        (inst / n).write_text("", encoding="utf-8")
    box["monkeypatch"].setattr(Path, "home", lambda: box["tmp"] / "home")
    assert launch._tools(c).state == "done"
    plan, apply = launch._hooks(c).commands
    assert plan.startswith("pwsh -NoProfile -File ") and "-Personal" in plan and apply == plan + " -Apply"


def test_a_profile_s_extras_not_installed_stay_the_owner_s(box):
    box["monkeypatch"].setattr(launch, "_extras_missing", lambda reg, on: {"tui"})
    s = launch._profile(ctx(box, {"profile": {"base": "default"}}))
    assert (s.who, s.state) == ("owner", "todo") and "tui not installed yet" in s.line


def test_a_profile_s_unknown_component_is_refused(box):
    s = launch._profile(ctx(box, {"profile": {"components": {"no-such-thing": True}}}))
    assert s.state == "failed" and "no-such-thing" in s.line
    assert any("hosts.box1.profile.components names 'no-such-thing'" in e for e in tiers.check(None))


@pytest.mark.parametrize("marker", ["CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "BRAIN_AGENT_SESSION"])
def test_any_marker_of_an_agent_s_session_refuses(marker):
    assert marker in launch.session_of({marker: ""}) and launch.session_of({"PATH": "x"}) == ""


def test_an_install_command_that_ends_well_and_did_nothing_is_failed(box):
    declare(box, {**RECIPE, "install": [{**TIMER, "expect": "never said"}]})
    gestures_done(box)
    _, s = run_apply(box, {**RECIPE, "install": [{**TIMER, "expect": "never said"}]})
    assert s["install:capture-timer"].state == "failed" and "still to do" in s["install:capture-timer"].line


def test_a_project_s_command_runs_in_its_root_without_a_shell(box, tmp_path):
    """The real runner: the argv as given (a quote, a $ and a newline-free word kept), the project's root as folder."""
    import sys
    from brain.engineclone import bounded
    (box["repos"] / "lab" / "tools").mkdir(parents=True)
    (box["repos"] / "lab" / "tools" / "timer.py").write_text(
        "import os, sys\nprint(os.getcwd())\nprint(sys.argv[1:])\n", encoding="utf-8")
    c = ctx(box, {"projects": ["lab"], "schedules": False, "install": [
        {"name": "t", "project": "lab", "argv": ["py", "tools/timer.py", "a b", "$HOME;'\"%x%"], "expect": "nothing"}]})
    c.run, c.env = bounded, dict(os.environ)
    box["monkeypatch"].setattr(launch.Ctx, "which", lambda self, n: sys.executable)
    c.states["linger"] = launch.Step("linger", launch.OWNER, launch.DONE, "")
    rc, out, _, _ = c.ask(launch._program(c, c.recipe.install[0].argv, box["repos"] / "lab"), cwd=box["repos"] / "lab")
    assert rc == 0 and Path(out.splitlines()[0]).resolve() == (box["repos"] / "lab").resolve()
    assert out.splitlines()[1] == repr(["a b", "$HOME;'\"%x%"])


def test_an_agent_session_never_runs_a_project_s_command_nor_the_apply(box, monkeypatch, capsys):
    declare(box, RECIPE)
    gestures_done(box)
    (box["repos"] / "lab").mkdir()
    c = ctx(box, CLAUDECODE="1")
    assert by_name(launch.read(c))["install:capture-timer"].state == "unknown"
    assert not any(call[0].endswith("python3") for call in box["tools"].calls)
    assert launch.main(None, do=True, ctx=c) == 2
    said = capsys.readouterr()
    assert "--apply refused" in said.err and "CLAUDECODE" in said.err and box["sched"].tasks == {}
    assert not launch.report_file().exists()


def test_a_machine_whose_identity_is_in_doubt_is_not_settled(box, capsys):
    c = ctx(box)
    box["monkeypatch"].setattr(machine, "identity", lambda *a, **k: {"doubt": "a cloned image?", "state": "moved"})
    assert launch.main(None, do=True, ctx=c, as_json=True) == 2
    rep = json.loads(capsys.readouterr().out)
    assert "a cloned image?" in rep["refused"] and not rep["ok"] and not (box["repos"] / "lab").exists()


# --- the recipe's effect on the other commands ---

def test_schedules_off_runs_none_and_removes_what_was_installed(box):
    _, s = run_apply(box)
    assert list(box["sched"].tasks) == ["alerts-pass"]
    _, s = run_apply(box, {**RECIPE, "schedules": False})
    assert box["sched"].tasks == {} and s["schedules"].line == "none declared for this machine (the recipe: schedules off)"
    assert schedule.watch(projects.load(None), here="box1") is None
    assert schedule.watch(projects.load(None), here="box2") is not None   # another machine's schedules stay


def test_projects_clone_plans_the_recipe_s_projects_alone(box, capsys):
    declare(box, {"projects": ["lab"]})
    assert cli.main(["projects", "clone", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert [t["rel"] for t in doc["targets"]] == ["reg", "lab", "engine"] and doc["projects"] == ["lab"]
    declare(box, {})   # none named: the whole registry, as before
    cli.main(["projects", "clone", "--json"])
    doc = json.loads(capsys.readouterr().out)
    assert "other" in [t["rel"] for t in doc["targets"]] and doc["projects"] is None
    declare(box, {"projects": ["lab"]})
    cli.main(["projects", "clone", "--project", "other", "--json"])
    assert [t["rel"] for t in json.loads(capsys.readouterr().out)["targets"]] == ["other"]


def test_the_profile_is_the_recipe_s_until_the_machine_says_another(box):
    c = ctx(box, {"profile": {"base": "lite"}})
    assert tiers.choice(None).base == "lite" and tiers.choice(None).source == "recipe"
    assert launch._profile(c).state == launch.DONE
    reg, _ = tiers.registry(None)
    tiers.write(tiers.plan(reg, tiers.choice(None), "default", [], [], None))
    step = launch._profile(c)
    assert step.state == launch.TODO and step.commands == ["brain profile set lite"]
    assert step.run()[0] == 0 and launch._profile(c).state == launch.DONE


# --- what is left, for the owner's queue ---

def test_the_gestures_left_are_in_the_queue_until_the_next_apply(box, capsys):
    run_as(box, 1000)
    declare(box, RECIPE)
    reg = box["repos"] / "reg"
    for f in (box["tmp"] / "cfg").iterdir():   # the personal brain is the registry's folder here
        shutil.copy(f, reg / f.name)
    box["monkeypatch"].setenv("BRAIN_CONFIG", str(reg / "config.json"))

    def apply() -> int:
        c = launch.context(None, run=box["tools"], env={"USER": "ada"}, platform="linux")
        return launch.main(None, do=True, ctx=c)

    def rows(name: str) -> dict:
        p = projects.load(None)[name]
        entries = queue.build(p, kinds=("action",), with_graph=False, transcripts=False, fc={})["entries"]
        return {e["id"]: e for e in entries if e["source"] == "launch"}

    assert apply() == 0
    mine = rows("home")
    assert set(mine) == {"launch-linger", "launch-github", "launch-claude", "launch-hooks", "launch-git",
                         "launch-seat:claude-code", "launch-topic"}
    assert "sudo loginctl enable-linger ada, then brain launch --apply" in mine["launch-linger"]["how"]
    assert mine["launch-linger"]["title"].startswith("box1: lingering off")
    assert rows("lab") == {}
    with pytest.raises(queue.QueueError, match="brain launch --apply reads the machine again"):
        queue.done(reg, "launch-linger", at="2026-12-20T00:00:00Z")
    gestures_done(box)
    assert apply() == 0
    assert rows("home") == {}


@pytest.mark.parametrize("text", ["", "{", "[]", '{"v": 9}', '{"v": 1}'])
def test_a_report_that_does_not_read_takes_nothing_from_the_queue(box, text):
    launch.report_file().parent.mkdir(parents=True)
    launch.report_file().write_text(text, encoding="utf-8")
    assert launch.left() == {}


def test_another_machine_s_report_is_not_this_one_s(box):
    c = ctx(box)
    launch.save(launch.report(c, launch.read(c), lifecycle.APPLY, lifecycle.stamp()))
    assert launch.left()["machine"] == "box1"
    box["monkeypatch"].setenv("BRAIN_MACHINE", "box2")
    assert launch.left() == {}


# --- the command line ---

def test_the_command_line(box, capsys):
    declare(box, {"github": "both"})
    assert cli.main(["launch"]) == 2
    assert "github: login or token" in capsys.readouterr().err
    assert cli.main(["launch", "--json"]) == 2
    rep = json.loads(capsys.readouterr().out)
    assert rep["refused"] and rep["steps"] == []
    declare(box, RECIPE)
    box["monkeypatch"].setattr("brain.engineclone.bounded", box["tools"])
    assert cli.main(["launch", "--json"]) == 0
    assert lifecycle.read(json.loads(capsys.readouterr().out))["mode"] == "plan"


def test_no_personal_brain_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "none.json"))
    assert cli.main(["launch"]) == 2
    assert "none.json not found" in capsys.readouterr().err


# --- the printed commands and the real hook ---

@pytest.mark.parametrize("platform, words, want", [
    ("linux", ["sh", "/a b/x.sh"], "sh '/a b/x.sh'"),
    ("linux", ["x", "it's $HOME"], "x 'it'\"'\"'s $HOME'"),
    ("win32", ["python", "D:\\a b\\x.py", "it's", "%x%", "$y"], "python 'D:\\a b\\x.py' 'it''s' '%x%' '$y'"),
    ("win32", ["C:\\Program Files\\t.exe", "-a"], "& 'C:\\Program Files\\t.exe' -a"),
    ("win32", ["cd", "C:\\x\u2019; calc; \u2019y"], "cd 'C:\\x\u2019\u2019; calc; \u2019\u2019y'"),
])
def test_a_printed_command_is_quoted_for_its_shell(box, platform, words, want):
    assert ctx(box, platform=platform).typed(words) == want


def test_the_last_line_says_what_failed_apart_from_what_is_to_do(box):
    """« 0 of yours, 1 of the brain's » was the same for a step to do and for one that failed."""
    declare(box, RECIPE)
    gestures_done(box)
    c = ctx(box)
    to_do = "\n".join(launch.render(c, launch.read(c)))
    assert "left     to do: 0 of yours, 3 of the brain's, 0 check(s); nothing was changed" in to_do and "failed" not in to_do
    box["tools"].apply_code = 3
    failed = "\n".join(launch.render(c, launch.apply(c), applied=True))
    assert "left     to do: 0 of yours, 0 of the brain's, 0 check(s); 1 failed: install:capture-timer" in failed
    assert "next     read above why install:capture-timer failed" in failed and "next     brain launch" not in failed
    box["tools"].apply_code, box["tools"].slow = 0, {"loginctl"}
    unknown = "\n".join(launch.render(c, launch.read(c)))
    assert "; not read: linger;" in unknown and "failed" not in unknown.split("left     ")[1]
    alone = "\n".join(launch.render(c, [launch.Step("linger", launch.OWNER, launch.UNKNOWN, "slow")]))
    assert "next     brain launch again, which reads what did not answer" in alone and "settled" not in alone


def test_no_example_the_plan_prints_is_taken_for_a_value(box):
    """The seat's command, pasted as printed, declared a seat named ACCOUNT, and the launch said done."""
    import shlex
    steps = by_name(launch.read(ctx(box)))
    for command in steps["seat:claude-code"].commands:
        with pytest.raises(seat.SeatError):
            seat.plan(shlex.split(command)[3])
    assert steps["git"].commands == [launch.TYPE_NAME]
    text = "\n".join(cmd for s in steps.values() for cmd in s.commands)
    assert "Your Name" not in text and "example.com" not in text and "\n" not in "".join(
        cmd for s in steps.values() for cmd in s.commands)


@pytest.mark.skipif(os.name != "posix" or _bash() is None, reason="bash's own line")
@pytest.mark.parametrize("typed, name, mail", [
    ("Ada L\nada@home.example\ny\n", "Ada L", "ada@home.example"), ("\n\ny\n", "Before", None),
    ("$(id) 'x\n\ny\n", "$(id) 'x", None), ("", "Before", None),
    ("brain seat set @ACCOUNT --default\n\n\n", "Before", None),       # the next line, pasted with it
    ("Ada L\nada@home.example\nn\n", "Before", None)])
def test_the_identity_line_asks_and_keeps_what_is_set(tmp_path, typed, name, mail):
    env = {"HOME": str(tmp_path), "PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1"}

    def git(key):
        return subprocess.run(["git", "config", "--global", key], env=env, capture_output=True, text=True).stdout.strip()
    subprocess.run(["git", "config", "--global", "user.name", "Before"], env=env, check=True)
    r = subprocess.run([_bash(), "-c", launch.TYPE_NAME], env=env, input=typed, capture_output=True, text=True, timeout=30)
    assert (git("user.name"), git("user.email") or None) == (name, mail), r.stderr
    assert name in r.stdout.splitlines()        # read back
    assert ("not done: git needs both" in r.stdout) is (mail is None)
    assert "'" not in launch.TYPE_NAME and "!" not in launch.TYPE_NAME      # the record line quotes it


def test_windows_asks_for_the_identity_on_one_line(box):
    s = launch._identity(ctx(box, platform="win32"))
    assert s.commands == [launch.TYPE_NAME_PWSH] and "\n" not in s.commands[0]


def test_no_line_for_windows_holds_a_double_quote(box):
    """Windows PowerShell 5.1 does not escape them for a program: the record line was split, and refused."""
    c = ctx(box, platform="win32")
    steps = launch.read(c)
    assert "git config --global user.name" in launch.blocker(c, steps)
    assert not [cmd for cmd in (launch.blocker(c, steps), *(x for s in steps for x in s.commands)) if '"' in cmd]


PWSH = next((p for p in map(shutil.which, ("pwsh", "powershell")) if p and "/snap/" not in p), None)


@pytest.mark.skipif(PWSH is None, reason="no PowerShell")
@pytest.mark.parametrize("typed, says", [(["Ada L", "ada@x", "y"], ["Ada L", "ada@x"]), (["Ada L", "ada@x", ""], ["not done: git needs both"]),
                                         (["", "", "y"], ["not done: git needs both"])])
def test_powershell_asks_writes_on_a_y_and_passes_the_seat_s_example_whole(box, typed, says):
    """Read-Host and git are functions of the test's: nothing is asked nor written on the machine."""
    fake = ("$script:a = [Collections.Queue]@(" + ", ".join(f"'{t}'" for t in typed) + "); $script:c = @{}; "
            "function Read-Host { $script:a.Dequeue() }; "
            "function git { if ($args.Count -eq 4) { $script:c[$args[2]] = $args[3] } else { $script:c[$args[2]] } }; "
            "function brain { $args -join ' ' }; ")
    line = by_name(launch._seats(ctx(box, platform="win32")))["seat:claude-code"].commands[0]
    r = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-Command", f"{fake}{launch.TYPE_NAME_PWSH}; {line}"],
                       capture_output=True, text=True, timeout=60)
    assert r.stdout.splitlines() == [*says, "seat set @ACCOUNT --default"], r.stderr


def test_every_brain_command_the_plan_prints_parses(box):
    c = ctx(box, {**RECIPE, "harnesses": ["claude-code", "cursor"], "profile": {"base": "lite"}})
    import shlex
    parser = cli.build_parser(["--help"])
    for s in launch.read(c):
        for command in s.commands:
            words = shlex.split(command)
            if words[0] == "brain":
                parser.parse_args(words[1:])


@pytest.mark.skipif(_bash() is None, reason="no bash")
def test_the_rules_are_read_from_the_plugin_s_real_hook(box):
    from brain.engineclone import bounded
    declare(box, RECIPE)
    where = plugin_installed(box)
    c = ctx(box)
    c.run, c.env = bounded, dict(os.environ)
    box["monkeypatch"].setattr(launch, "_bash", lambda c: _bash())
    s = launch._rules(c)
    assert s.state == launch.DONE and "a session starts with the rules" in s.line, s.line
    assert not (box["home"] / "session-rules").exists()   # no session was marked as started
    (where / "hooks" / "inject-rules.sh").write_text("echo not json\n", encoding="utf-8")
    assert launch._rules(c).state == launch.FAILED


@pytest.mark.skipif(_bash() is None, reason="no bash")
def test_a_login_shell_is_asked_for_names_never_for_values(box):
    from brain.engineclone import bounded
    home = box["tmp"] / "home"
    (home / ".bash_profile").write_text(f"export BRAIN_NTFY_TOPIC={SECRET}\nNOT_EXPORTED=x\n", encoding="utf-8")
    c = ctx(box)
    c.env = {**os.environ, "HOME": str(home), "OTHER_TOPIC": "set in this shell alone"}
    seen = []

    def run(argv, **kw):
        p = bounded([_bash(), *argv[1:]], **kw)
        seen.append(p.stdout)
        return p
    c.run = run
    assert launch._set_names(c, ["BRAIN_NTFY_TOPIC", "OTHER_TOPIC", "NOT_SET", "NOT_EXPORTED", "bad;name"]) == ({"BRAIN_NTFY_TOPIC"}, "")
    assert seen == ["set:BRAIN_NTFY_TOPIC\n"]


# --- round 2 of the review: states with no way out, and one reading of the recipe ---

CRONTAB = "0 1 * * * /usr/bin/mine\n*/15 * * * * /bin/bash -lc 'x' # brain schedule alerts-pass\n"


class UserTimers(Scheduler):
    label = schedule.Systemd.label


def in_the_crontab(box, text: str | None) -> None:
    """alerts-pass recorded by a run in a shell without the user's manager, which answers now; the crontab holds
    ``text`` (None: it does not read)."""
    sched = box["sched"] = UserTimers()
    box["monkeypatch"].setattr(schedule, "system", lambda *a, **k: sched)
    code = (1, "", "denied") if text is None else (0, text, "")
    box["monkeypatch"].setattr(schedule.Cron, "_lines", lambda self: None if code[0] else text.splitlines())
    schedule._record({"alerts-pass": {"system": schedule.Cron.label, "where": "crontab"}})


def test_schedules_wait_when_the_lingering_does_not_read(box):
    declare(box, RECIPE)
    gestures_done(box)
    box["tools"].slow, box["tools"].manager = {"loginctl"}, 1
    _, s = run_apply(box)
    assert s["linger"].state == "unknown" and s["schedules"].state == "waits" and box["sched"].tasks == {}


def test_a_task_left_in_the_crontab_has_a_way_out(box):
    declare(box, RECIPE)
    gestures_done(box)
    in_the_crontab(box, CRONTAB)
    _, s = run_apply(box)
    assert (s["schedules"].who, s["schedules"].state) == ("owner", "todo")
    (command,) = s["schedules"].commands
    assert "-e '# brain schedule alerts-pass$'" in command and "| crontab" not in command
    assert box["sched"].tasks == {}   # never twice
    in_the_crontab(box, "0 1 * * * /usr/bin/mine\n")   # the owner's command done
    assert launch._schedules(ctx(box)).line == "move alerts-pass"
    _, s = run_apply(box)
    assert s["schedules"].state == "done" and list(box["sched"].tasks) == ["alerts-pass"]
    assert schedule.installed()["alerts-pass"]["system"] == schedule.Systemd.label


def test_a_crontab_that_does_not_read_is_never_taken_for_empty(box):
    declare(box, RECIPE)
    gestures_done(box)
    in_the_crontab(box, None)
    _, s = run_apply(box)
    assert s["schedules"].state == "unknown" and box["sched"].tasks == {}


@pytest.mark.skipif(_bash() is None, reason="no bash")
@pytest.mark.parametrize("case, ok, left", [
    ("as printed", True, b"0 1 * * * /usr/bin/mine\n0 2 * * * /srv/sauvegard\xe9/run\n"),   # a line that is not UTF-8
    ("only the brain's", True, b""),
    ("crontab -l fails", False, None),          # nothing is installed: never an empty crontab
    ("pasted on two lines", False, None),
])
def test_the_crontab_line_keeps_every_other_task(box, tmp_path, case, ok, left):
    declare(box, RECIPE)
    in_the_crontab(box, CRONTAB)
    c = ctx(box)
    launch._linger(c)
    (command,) = launch._schedules(c).commands
    if case == "pasted on two lines":
        head, tail = command.split("grep -av ")
        command = head + "grep -av\n" + tail
    ours = b"".join(ln for ln in CRONTAB.encode().splitlines(keepends=True) if b"brain schedule" in ln)
    old, new = tmp_path / "old", tmp_path / "new"
    old.write_bytes(ours if case == "only the brain's" else CRONTAB.encode() + b"0 2 * * * /srv/sauvegard\xe9/run\n")
    read = "return 1" if case == "crontab -l fails" else f'cat "{old.as_posix()}"'
    fake = f'crontab() {{ if [ "$1" = -l ]; then {read}; else cat "$1" > "{new.as_posix()}"; fi; }}; '
    r = subprocess.run([_bash(), "-c", fake + command], timeout=30, capture_output=True,
                       env={**os.environ, "HOME": tmp_path.as_posix(), "LC_ALL": "C.UTF-8"})
    assert (r.returncode == 0) is ok, r.stderr
    assert (new.read_bytes() if new.exists() else None) == left
    if ok:
        assert (tmp_path / "crontab.before").read_bytes() == old.read_bytes()


def test_a_task_kept_for_an_absent_project_is_shown(box):
    f = box["repos"] / "reg" / "projects.yaml"
    f.write_text(REGISTRY.replace("  root: ../other\n", "  root: ../other\n  schedules: ops/s.yaml\n"), encoding="utf-8")
    declare(box, RECIPE)
    gestures_done(box)
    run_apply(box)
    f.write_text(f.read_text(encoding="utf-8").replace("alerts-pass:", "alerts-two:"), encoding="utf-8")
    c, s = run_apply(box)
    assert s["schedules"].state == "unknown" and "schedule alerts-pass kept" in s["schedules"].line
    assert "settled" not in "\n".join(launch.render(c, list(s.values())))


def test_schedules_off_is_not_done_while_no_scheduler_answers(box):
    run_apply(box)
    box["monkeypatch"].setattr(schedule, "system", lambda *a, **k: None)
    s = launch._schedules(ctx(box, {**RECIPE, "schedules": False}))
    assert s.state == "unknown" and "alerts-pass" in s.line


def test_no_gh_gives_the_line_that_prints_its_install_first(box):
    box["monkeypatch"].setattr(launch, "_clone_of_engine", lambda c: Path(launch.__file__).resolve().parents[4])
    s = launch._github(ctx(box, LACKS="gh"))
    assert s.state == "todo" and s.commands[0].startswith("sh ") and "preflight.sh" in s.commands[0]
    assert s.commands[1:] == [launch.TYPE_TOKEN]
    box["monkeypatch"].setattr(launch, "_clone_of_engine", lambda c: None)
    s = launch._github(ctx(box, LACKS="gh"))
    assert "docs/launch.md" in s.line and s.commands == [launch.TYPE_TOKEN]


def test_a_plan_that_fails_before_the_lingering_waits_for_it(box):
    (box["repos"] / "lab").mkdir()
    box["tools"].plan_code = 1
    s = by_name(launch.read(ctx(box)))["install:capture-timer"]
    assert s.state == "waits" and "exit 1" in s.line


def test_the_schedules_switch_is_read_with_the_rest_of_the_recipe(box, tmp_path):
    """--root's config.json, which holds the recipe tried, not the pointer's."""
    other = tmp_path / "wt"
    shutil.copytree(BRAIN.parent, other)
    data = json.loads((other / "config.json").read_text(encoding="utf-8"))
    data["hosts"] = {"box1": {"schedules": False}}
    (other / "config.json").write_text(json.dumps(data), encoding="utf-8")
    (other / "projects.yaml").write_text(REGISTRY, encoding="utf-8")
    box["monkeypatch"].delenv("BRAIN_CONFIG", raising=False)
    box["monkeypatch"].delenv("BRAIN_PROJECTS", raising=False)
    live = [s.name for s in schedule.declared(projects.load(other)) if s.here("box1")]
    assert live == []


def test_a_key_that_is_no_machine_name_is_one_for_no_reader(box):
    declare(box, {})
    _config(box["tmp"], box["monkeypatch"], {"Box1": {"schedules": False, "projects": ["lab"]}})
    assert schedule.machines_off(config.load().data) == frozenset() or "box1" not in schedule.machines_off(config.load().data)
    assert not launch.recipe(config.load().data, "box1").declared
    assert any("hosts.Box1" in e and "box1" in e for e in config.check())
    _config(box["tmp"], box["monkeypatch"], {"Box1": {"ecc": True}})   # no recipe in it: as before
    assert not any("hosts.Box1" in e for e in config.check())


@pytest.mark.parametrize("entry", [{"projects": "lab"}, {"schedules": "false"}, {"profile": {"components": {"tui": "false"}}},
                                   {"profile": "lite"}])
def test_a_value_of_the_wrong_type_is_an_error_for_every_reader(box, entry, capsys):
    from brain import projectclone
    declare(box, entry)
    with pytest.raises(launch.RecipeError):
        launch.recipe(config.load().data, "box1")
    if "projects" in entry:
        with pytest.raises(projectclone.RootError):
            projectclone.plan(None)
        assert cli.main(["projects", "clone"]) == 2
    elif "schedules" in entry:
        with pytest.raises(schedule.ScheduleError):
            schedule.declared(projects.load(None))
    else:
        with pytest.raises(tiers.TierError):
            tiers.choice(None)
        assert cli.main(["profile", "render"]) == 2
        assert "hosts.box1.profile" in capsys.readouterr().err
        assert tiers.choice(None, strict=False).base == tiers.BUILT_IN   # what a health check reads


def test_a_wrong_recipe_profile_turns_no_stack_outside_the_profile_into_a_down(box, monkeypatch):
    seen = []

    def active(entries, ch):
        seen.append(ch.base)
        return set(), []
    monkeypatch.setattr(tiers, "active", active)
    monkeypatch.setattr(tiers, "stack_entries", lambda reg: {"big": type("E", (), {"declared": True})()})
    declare(box, {"profile": "lite"})
    assert list(tiers.outside(None, {})) == ["big"] and seen == [tiers.BUILT_IN]


def test_a_wrong_schedules_value_is_said_when_the_only_schedules_are_in_an_absent_checkout(box, capsys):
    f = box["repos"] / "reg" / "projects.yaml"
    f.write_text("home:\n  root: .\nother:\n  root: ../nothere\n  schedules: ops/s.yaml\n", encoding="utf-8")
    declare(box, {"schedules": "false"})
    assert schedule.install(projects.load(None), False, here="box1") == 2
    assert "schedules" in capsys.readouterr().err
