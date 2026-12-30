"""Stage 2 of a launch (wi-brain-launch-recipe; docs/launch.md): ``brain launch`` settles the machine it runs on.

**The recipe** is data: the machine's entry in config.json, ``hosts.<machine>`` (:func:`recipe`): the profile it runs,
the registry's projects it holds, its harnesses, whether it runs schedules, the GitHub credential it should hold, the
projects' own install commands it needs, its launch's work item; beside ``repos_root`` (brain.projectclone). A machine
with no entry gets the smallest recipe: the registry's own project, Claude Code, every schedule declared for it.

**The steps** (:func:`read`) are read from the machine each time, never from a record of a former run: a run cut
between two steps is resumed by the next one, and a settled machine's second run changes nothing. Each is one of:

  done      nothing to do (or ``skipped``: nothing of the kind on this machine)
  todo      to do: the owner's gesture, with its exact command, or what ``--apply`` does
  waits     it comes after another step that is still to do
  unknown   it could not be read (a tool slow, down or answering something else): never taken for done
  failed    it was tried and failed, or a check did not pass

Three parts, in order: **the owner's gestures** (a password, a secret, an account, a pull request: printed, never
run), **the brain's steps** (``--apply``: the profile, the clones, the schedules, the projects' install commands), each
by the command that exists already, and **the checks** (the rules a session starts with, brain doctor's errors).

**What it never does.** It runs on the machine it settles and reaches no other one. It runs no ``sudo``. The GitHub
token is typed by the owner into ``gh auth login --with-token``: this module never reads, stores, prints or passes
one. It reads the login's state from the headers GitHub answers ``gh api rate_limit`` with (its scopes: an account's
login has some, a fine-grained token none; its expiry), and prints no other word of that answer. An answer with neither
may be the one GitHub gives to nobody: the status of ``gh api user`` tells. The Claude login is
Claude Code's own (``claude auth login``): this module reads two fields of ``claude auth status``, logged in or not and
until when, and never the account, nor a key. A credential written
in the registry's ``origin`` URL is another matter: the clones keep that URL (brain.projectclone; docs/launch.md). A notification topic
is said set or not, never shown.
Where a token is due (off the owner's own PCs) it also asks GitHub for the list of the private repos that token reads and
compares it with the machine's, both ways: how many are others, never which, and which of the machine's own it lacks.

**A line to paste** works as it is printed, or refuses: one line, never a block; an example is no value its reader takes
(the seat's), or the line asks (the token's, git's identity).

**A project's install command** (``install``) belongs to the project: the brain knows its name, its project, the
command whose run changes nothing (``argv``), what that prints once nothing is left (``expect``) and the arguments that
apply it. It runs in the project's root, never through a shell, after the clones, and waits for the lingering session
on Linux (a user timer stops with the session until then). An agent's session does not run it, not even its plan: the
owner guard cannot see what a declared command holds.

**The apply** is the owner's, in their own terminal (``brain launch --apply`` is a gesture of brain.gestures; it creates
scheduled tasks). It runs the brain's steps, then reads everything again: the report is what that second reading says.
``<BRAIN_HOME>/launch/report.json`` keeps it, and ``brain queue`` lists the gestures it left (:func:`left`) until the
next apply.

**The report** (``--json``, and the file) is a ``lifecycle.report/v1`` document (brain.lifecycle): the brick
``machine``, its verb ``install``, one step per step above. Three keys are added to each step, which a reader of the
format ignores: ``state``, ``who`` (owner, brain, check) and ``commands`` (what to type, in order); one to the
document, ``item`` (the machine's launch item, null when its recipe names none).
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import __version__, config, lifecycle, machine, paths, projects
from .launchrecipe import CLAUDE, Install, Recipe, RecipeError, _registry, check, recipe

BRICK, VERB = "machine", "install"
DONE, SKIPPED, TODO, WAITS, UNKNOWN, FAILED = "done", "skipped", "todo", "waits", "unknown", "failed"
OK = {DONE: True, SKIPPED: True, FAILED: False, TODO: None, WAITS: None, UNKNOWN: None}   # a step's ok in the report
OWNER, BRAIN, CHECK = "owner", "brain", "check"
ASK_S = 20.0          # a tool asked for its state (gh, git, loginctl)
PLAN_S = 60.0         # a project's install command, its plan
APPLY_S = 900.0       # the same, applied
# typed in bash: the token is read with no echo, given to gh by a pipe (printf is the shell's own: no argument shows it).
# Asked again until it is a fine-grained one: gh, given an empty token, opens its browser login, which reaches the whole
# account. The echo stays off between two tries too (a long wrong paste would show there). gh stores nothing while a
# token is in the environment, and follows GH_HOST. Then the login in place is read back, by a question GitHub answers
# to nobody unknown: an account's login has a scopes header (gh writes it X-Oauth-Scopes; GitHub names it X-OAuth-Scopes
# in every answer). In a subshell, which keeps nothing; Ctrl-Z is left out: the shell would put the echo back, and fg
# would not take it off again. preflight.sh and docs/launch.md print the same line (a test compares them); no apostrophe
# in it: the record line quotes it.
TYPE_TOKEN = ('(unset GH_TOKEN GITHUB_TOKEN; export GH_HOST=github.com; trap "stty echo" EXIT; trap "" TSTP; stty -echo; '
              'while :; do printf "GitHub token, github_pat_... (nothing shows): "; read -rs T || exit; echo; '
              'case $T in github_pat_*) break;; esac; done; '
              'printf %s "$T" | gh auth login --with-token && gh auth setup-git || echo "not done: see above"; '
              'case $(gh api -i user) in *X-Oauth-Scopes*) echo "login: the WHOLE account";; '
              'HTTP/?.?" 200"*) echo "login: a fine-grained token";; *) echo "login: not known";; esac)')
# git takes any text for a name, an example's too: the line asks, writes on a y alone (a line pasted after it by accident
# is read as an answer), keeps what is set on a bare Enter, then reads it back.
# preflight.sh prints the same line (a test compares them); no apostrophe in it, as above.
TYPE_NAME = ('(printf "Your name on the commits (Enter keeps the one set): "; read -r N; '
             'printf "Your e-mail on them (the same): "; read -r E; '
             'printf "Write [%s] [%s]? y, then Enter: " "$N" "$E"; read -r Y; if [ "$Y" = y ]; then '
             '[ -z "$N" ] || git config --global user.name "$N"; [ -z "$E" ] || git config --global user.email "$E"; fi; '
             'echo; git config --global user.name && git config --global user.email || echo "not done: git needs both")')
# no double quote here: Windows PowerShell 5.1 does not escape them for a program, and the record line holds this one
TYPE_NAME_PWSH = ("$n = Read-Host 'Your name on the commits (Enter keeps the one set)'; "
                  "$e = Read-Host 'Your e-mail on them (the same)'; "
                  "if ((Read-Host ('Write [' + $n + '] [' + $e + ']: y, then Enter')) -eq 'y') { "
                  "if ($n) { git config --global user.name $n }; if ($e) { git config --global user.email $e } }; "
                  "$n = git config --global user.name; $e = git config --global user.email; "
                  "if ($n -and $e) { $n; $e } else { 'not done: git needs both' }")
GH_TOKENS = ("GH_TOKEN", "GITHUB_TOKEN")      # gh takes the first one set, before the login it holds
NO_LOGIN = "no GitHub login here"
SOON = timedelta(days=14)
CLAUDE_SETUP = "https://code.claude.com/docs/en/setup"
TOKEN_PAGE = "https://github.com/settings/personal-access-tokens/new"
# what the brain writes with it: a push, a pull request, the review's status on its head (brain review stamp --pr).
# start.sh, preflight.sh and docs/launch.md say the same (a test compares them)
TOKEN_RIGHTS = "Contents, Pull requests and Commit statuses read and write"
LINGER = Path("/var/lib/systemd/linger")      # systemd keeps a user's lingering as a file there
SYSTEMD = Path("/run/systemd/system")         # there when systemd is the init
ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# a remote on github.com, its user and password taken out (projectclone.redact takes ssh://git@'s git@ too)
_GITHUB = re.compile(r"^(?:https?://(?:www\.)?github\.com/|(?:git@)?github\.com:|ssh://(?:ssh\.)?github\.com(?::\d+)?/)"
                     r"(?P<slug>[^/\s]+/[^/\s]+?)(?:\.git)?/?$")
_COLOUR = re.compile(r"\x1b\[[0-9;]*m")       # around the names of gh's headers, when the environment forces colours
_SLUG = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")
_PAGE = 100                                   # the most repos GitHub lists in one answer
Runner = Callable[..., subprocess.CompletedProcess]


# --- the machine, asked ---

@dataclass
class Step:
    name: str
    who: str
    state: str
    line: str
    commands: list[str] = field(default_factory=list)
    rc: int | None = None
    run: Callable[[], tuple[int, str]] | None = field(default=None, repr=False)   # the apply: (exit code, what to say)

    def row(self) -> dict:
        """The step in the report: lifecycle's keys, then the launch's own."""
        ok = OK[self.state]
        return {**lifecycle.step(self.name, ok, rc=self.rc, why=self.line), "state": self.state, "who": self.who,
                "commands": list(self.commands)}


@dataclass
class Ctx:
    """What the steps read: the personal brain and its config, the recipe, how a program is run."""
    root: Path
    cfg: config.Config
    recipe: Recipe
    run: Runner
    env: Mapping[str, str]
    platform: str = sys.platform
    session: str = ""                   # why the owner's gestures do not run here: an agent's session
    applied: bool = False               # the reading after an apply: brain doctor may write its facts
    states: dict[str, Step] = field(default_factory=dict)   # the steps read so far, by name
    manager: bool = True                # systemd's user manager answers (read by the linger step)
    logged: bool = False                # GitHub takes gh's login and git uses it: enough to clone (the github step)

    @property
    def me(self) -> str:
        return self.recipe.machine

    @property
    def windows(self) -> bool:
        return self.platform == "win32"

    @property
    def linux(self) -> bool:
        return self.platform.startswith("linux")

    def left(self, name: str) -> bool:
        """The step ``name``, read before, is not done."""
        s = self.states.get(name)
        return s is not None and s.state not in (DONE, SKIPPED)

    def ask(self, argv: list[str], *, timeout: float = ASK_S, cwd: Path | None = None,
            env: Mapping[str, str] | None = None) -> tuple[int | None, str, str, str]:
        """(exit code, stdout, stderr, '') of a program; (None, '', '', why) when it could not run or did not end in
        time. Its whole process tree is stopped at the deadline."""
        try:
            p = self.run(argv, timeout=timeout, cwd=str(cwd) if cwd else None, env=dict(env or self.env), text=True,
                         encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return None, "", "", f"{Path(argv[0]).name} did not answer in {timeout:g} s"
        except (OSError, subprocess.SubprocessError) as exc:
            return None, "", "", f"{Path(argv[0]).name} could not run ({type(exc).__name__})"
        return p.returncode, p.stdout or "", p.stderr or "", ""

    def which(self, name: str) -> str | None:
        """The program ``name`` on the PATH, else in ``~/.local/bin`` (stage 0's home installs), which a shell that is
        no login shell may lack."""
        own = Path.home() / ".local" / "bin" / name
        return shutil.which(name, path=self.env.get("PATH")) or (
            str(own) if os.name != "nt" and own.is_file() and os.access(own, os.X_OK) else None)

    def typed(self, words: list[str] | tuple[str, ...]) -> str:
        """``words`` as the owner types them in this machine's shell: POSIX quotes, PowerShell's on Windows."""
        if not self.windows:
            return shlex.join(words)
        quote = "(['\u2018\u2019\u201a\u201b])"   # each ends a single-quoted text there: written twice
        out = [w if re.fullmatch(r"[A-Za-z0-9_./:\\=+-]+", w) else "'" + re.sub(quote, r"\1\1", w) + "'" for w in words]
        return ("& " if out[0].startswith("'") else "") + " ".join(out)


def context(root: Path | None = None, *, run: Runner | None = None, env: Mapping[str, str] | None = None,
            platform: str | None = None) -> Ctx:
    """The launch's context on this machine; :class:`RecipeError` when there is no personal brain, its config.json does
    not read or the recipe is wrong."""
    from .engineclone import bounded
    cfg = config.load(root)
    if cfg.file is None or cfg.error:
        raise RecipeError(cfg.error or "no personal brain on this machine: the engine's installer with -Personal FOLDER "
                                       "names it (docs/install.md)")
    env = os.environ if env is None else env
    try:
        projects.load(cfg.root)
    except Exception as exc:  # noqa: BLE001 - whatever the YAML reader raises: every step would meet it
        raise RecipeError(f"{projects.REGISTRY} does not read ({type(exc).__name__}): brain check says where") from None
    r = recipe(cfg.data, machine.name())
    wrong = [e for e in check(cfg) if e.startswith((f"config.json hosts.{r.machine}.", f"config.json hosts.{r.machine}:"))]
    if wrong:
        raise RecipeError("; ".join(wrong))
    return Ctx(cfg.root, cfg, r, run or bounded, env, platform or sys.platform, session_of(env))


def session_of(env: Mapping[str, str]) -> str:
    """Why the owner's gestures do not run here ('' when they do): any marker of an agent's session
    (brain.gestures.MARKER_NAMES), set even empty, as for the night run: clearing one is not enough."""
    from . import gestures
    var = next((v for v in gestures.MARKER_NAMES if v in env), "")
    return f"the apply is {config.name_of()}'s, not an agent's session's ({var} is set)" if var else ""


# --- the owner's gestures ---

def _declared(c: Ctx) -> Step:
    ident = machine.identity(c.cfg.data, write=False)
    if ident["doubt"]:
        return Step("recipe", OWNER, TODO, f"this machine's identity is in doubt: {ident['doubt']}", ["brain doctor"])
    r = c.recipe
    if not r.declared:
        return Step("recipe", OWNER, TODO, f"config.json names no hosts.{c.me}: the smallest recipe applies (the "
                    "registry's own project, Claude Code, every schedule). Declare the machine by a pull request: "
                    + (ident.get("declare") or f'"hosts": {{"{c.me}": {{}}}}'))
    said = ["projects " + ", ".join(["the registry's own", *r.projects]), "harnesses " + ", ".join(r.harnesses),
            "schedules " + ("on" if r.schedules else "off")]
    said += [f"GitHub {r.github}"] if r.github else []
    said += ["installs " + ", ".join(i.name for i in r.install)] if r.install else []
    anchor = f"; its anchor is not declared yet: {ident['declare']}" if ident.get("declare") else ""
    return Step("recipe", OWNER, DONE, f"config.json hosts.{c.me}: {'; '.join(said)}{anchor}")


def _clone_of_engine(c: Ctx) -> Path | None:
    """The engine's clone: the one the brain names (brain.engineclone), else ``~/brain-engine``, where stage 0 puts it."""
    from . import engineclone
    own = Path.home() / "brain-engine"
    return engineclone.find(c.root, c.cfg)[0] or (
        own if (own / "packages" / "brain" / "installer" / "install.ps1").is_file() else None)


def _stage0(c: Ctx) -> list[str]:
    """The command that runs stage 0 (installer/preflight.sh) from the engine's clone; [] without one."""
    clone = None if c.windows else _clone_of_engine(c)
    script = clone / "packages" / "brain" / "installer" / "preflight.sh" if clone else None
    return ["sh", str(script), "--personal", str(c.root)] if script is not None and script.is_file() else []


def _tools(c: Ctx) -> Step:
    """Stage 0 again (installer/preflight.sh, which only prints): what the machine still lacks."""
    if c.windows:
        return Step("tools", OWNER, SKIPPED, "stage 0 is for Linux and macOS")
    argv = _stage0(c)
    if not argv:
        return Step("tools", OWNER, SKIPPED, "stage 0 not read again: no clone of the engine on this machine")
    rc, out, _, why = c.ask(argv, timeout=PLAN_S)
    if rc == 0:
        return Step("tools", OWNER, DONE, "stage 0: nothing required is missing", rc=0)
    lacks = [ln.split(None, 1)[1].split(":")[0] for ln in out.splitlines()
             if re.match(r"missing\s+\S", ln) and "(optional)" not in ln and "a required tool" not in ln]
    if rc == 1 and lacks:
        return Step("tools", OWNER, TODO, f"stage 0: {', '.join(lacks)} missing; it prints the command for each",
                    [c.typed(argv)], rc)
    return Step("tools", OWNER, UNKNOWN, f"stage 0 could not be read: {why or f'exit {rc}'}", [c.typed(argv)], rc)


def _user(c: Ctx) -> str:
    import getpass
    try:
        return c.env.get("USER") or c.env.get("LOGNAME") or getpass.getuser()
    except (KeyError, OSError, ImportError):
        return ""


def _linger(c: Ctx) -> Step:
    if not c.recipe.schedules and not c.recipe.install:
        return Step("linger", OWNER, SKIPPED, "nothing runs on its own here: no lingering session needed")
    if c.windows:
        return Step("linger", OWNER, SKIPPED, "the Task Scheduler runs the tasks in your session: they need you "
                    "logged on (Windows keeps no lingering session)")
    if not c.linux:
        return Step("linger", OWNER, SKIPPED, "no scheduler of the brain on this system yet")
    if not SYSTEMD.is_dir() or not c.which("loginctl"):
        if c.which("crontab"):
            return Step("linger", OWNER, DONE, "no systemd here: the crontab runs without a login session")
        return Step("linger", OWNER, TODO, "neither systemd nor a crontab here: install cron with your package "
                    "manager (stage 0 prints the line)")
    user = _user(c)
    # entered by su - or sudo -iu, the user's manager does not answer: brain schedule would take the crontab instead
    up, _, _, _ = c.ask(["systemctl", "--user", "show-environment"])
    c.manager = up == 0
    rc, out, _, why = c.ask(["loginctl", "show-user", user, "-p", "Linger", "--value"])
    said = out.strip().lower()
    if rc is None:
        return Step("linger", OWNER, UNKNOWN, why)
    if said not in ("yes", "no"):   # no logind session for this user (su -, ssh without one): systemd's own file
        said = "yes" if (LINGER / user).exists() else "no"
    if said == "yes" and not c.manager:
        return Step("linger", OWNER, TODO, f"lingering on for {user}, but systemd's user manager does not answer in this "
                    f"shell: log in as {user} (ssh, not su nor sudo), then run brain launch again", rc=up)
    if said == "yes":
        return Step("linger", OWNER, DONE, f"lingering on for {user}: the timers run without a login session", rc=rc)
    root = getattr(os, "geteuid", lambda: 1)() == 0
    return Step("linger", OWNER, TODO, f"lingering off for {user}: the timers would stop with your last session",
                [c.typed([*([] if root else ["sudo"]), "loginctl", "enable-linger", user])], rc)


def _when(text: str) -> datetime | None:
    """GitHub's expiry header (``2027-02-01 09:00:00 UTC``, or with an offset) as a time; None when it is another."""
    text = text.strip().replace(" UTC", " +0000")
    for fmt in ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _headers(out: str) -> tuple[int | None, dict[str, str]]:
    """(the HTTP status, {header: value}, lowercase names) of what ``gh api -i`` prints; (None, {}) for another text."""
    head, _, _ = _COLOUR.sub("", out).replace("\r\n", "\n").partition("\n\n")
    first, *rest = head.split("\n")
    m = re.match(r"HTTP/[\d.]+ (\d{3})\b", first)
    if not m:
        return None, {}
    return int(m.group(1)), {k.strip().lower(): v.strip() for k, sep, v in (ln.partition(":") for ln in rest) if sep}


def github_repos(c: Ctx) -> tuple[list[str], int]:
    """(the GitHub repos, owner/name, this machine works on: the registry's own, first, and its recipe's, a checkout that
    is here by its own remote, one still to clone by the remote brain projects clone would give it; how many more it holds whose
    remote names none on github.com: an ssh alias, another host, no remote)."""
    from . import projectclone as pc
    urls = []
    try:
        plan = pc.plan(c.root, cfg_data=c.cfg.data, names=list(c.recipe.projects))
        for t in plan.targets:   # a path declared absolute has none in the plan: it is where the registry says
            where = Path(t.path) if t.path else (plan.registry or c.root) / os.path.expanduser(t.rel)
            # here: its own remote or none, never the one a clone would have (a local repo, a plain folder)
            urls.append((pc._origin(where) if where.is_dir() else pc.sibling_remote(plan.origin, where.name)) or t.rel)
        origin = plan.origin
    except (pc.RootError, OSError):
        urls, origin = list(c.recipe.projects), ""      # none of them can be named
    origin = origin or pc._origin(c.root)               # no registry: the brain's own repo
    if origin or not urls:
        urls.insert(0, origin or c.root.name)
    found = {u: _GITHUB.match(pc.redact(u)) for u in urls}
    return list(dict.fromkeys(m.group("slug") for m in found.values() if m)), sum(1 for m in found.values() if not m)


def _github(c: Ctx) -> Step:
    want = c.recipe.github or ("login" if c.windows else "")
    token = want == "token" or (not want and not c.windows)
    mine = github_repos(c)
    first = [r for r in mine[0] if _owner(r) == _owner(mine[0][0])]
    repos, more = ", ".join(first) or "this machine's repos", [r for r in mine[0] if r not in first]
    if more:
        repos += f", or else {', '.join(more)} (a token covers one owner's repos; a public one needs none)"
    # the token never shows as it is typed: read -s on POSIX, gh's own masked prompt on Windows
    how = ([TYPE_TOKEN] if token and not c.windows else ["gh auth login", "gh auth setup-git"])
    make = (f"a fine-grained token you create at {TOKEN_PAGE}: an expiry, only {repos}, {TOKEN_RIGHTS}; "
            + ("the line below, in bash, asks for it, showing nothing: paste it once, Enter" if not c.windows else
                                  "gh asks for it: « Paste an authentication token »") if token else
            "your GitHub login, typed by you")

    c.logged = False
    state, line, rc, variable, alone = _login(c, want, mine)
    # a variable: gh takes its token first and, but for the line above, which unsets both, stores no login while it is set
    given = [t for t in GH_TOKENS if c.env.get(t)]
    if variable or given and TYPE_TOKEN not in how:
        make = (f"take {' and '.join(given)} out of what sets it (your login file, say)"
                + (f"; then {make}" if alone or not variable else ""))
        how = [*(f"Remove-Item Env:{t}" if c.windows else f"unset {t}" for t in given),
               *(how if alone or not variable else [])]
    if c.which("gh") is None:   # its install first: stage 0 prints it, an optional tool missing being no error there
        stage0 = _stage0(c)
        how = [*([c.typed(stage0)] if stage0 else []), *how]
    if c.logged:   # a login wider than it should be, or not read to the end, still clones
        helper, used, _, why = c.ask(["git", "config", "--get-urlmatch", "credential.helper", "https://github.com"])
        # gh's own helper, or on an owner's PC the system's (which holds its own login); store, cache... hold nothing of gh's
        c.logged = "auth git-credential" in used or bool(
            want != "token" and not c.linux and re.search(r"manager|osxkeychain", used))
    if state == TODO:
        return Step("github", OWNER, TODO, f"{line}: {make}", how)
    if state == UNKNOWN:
        return Step("github", OWNER, UNKNOWN, line, ["gh auth status"], rc)
    if helper is None:
        return Step("github", OWNER, UNKNOWN, f"{line}; {why}")
    if not c.logged:
        return Step("github", OWNER, TODO, f"{line}; git does not use it yet", ["gh auth setup-git"])
    return Step("github", OWNER, DONE, line)


def _ask_gh(c: Ctx, gh: str, env: Mapping[str, str], *words: str) -> tuple[int | None, str, str, str]:
    """``gh api`` asked of github.com (:meth:`Ctx.ask`), whatever GH_HOST says. gh writes a device id in its state folder
    at its first run: it gets one of the plan's own, so that a plan leaves nothing in the home."""
    with tempfile.TemporaryDirectory(prefix="brain-launch-", ignore_cleanup_errors=True) as state:
        return c.ask([gh, "api", *words], env={**env, "GH_HOST": "github.com", "XDG_STATE_HOME": state,
                                               "GH_TELEMETRY": "0", "GH_NO_UPDATE_NOTIFIER": "1"})


def _named(c: Ctx, gh: str, env: Mapping[str, str], slug: str) -> tuple[str | None, bool]:
    """(the name GitHub gives the repo ``slug`` to this login, a renamed one's new name: gh follows; '' when it shows it
    none, a private repo it does not read being the same 404 as no repo; None when it did not say, whether gh ended)."""
    if not _SLUG.fullmatch(slug):
        return None, True
    rc, out, err, _ = _ask_gh(c, gh, env, f"repos/{slug}", "--jq", ".full_name")
    if rc == 0 and _SLUG.fullmatch(out.strip()):
        return out.strip(), True
    return "" if rc and "HTTP 404" in err else None, rc is not None


def _lacking(c: Ctx, gh: str, env: Mapping[str, str], slugs: list[str]) -> tuple[list[str], set[str], list[str]]:
    """(those of ``slugs``, the machine's repos GitHub's list lacks, that the token does not read; the names, lowercase,
    of the others; those GitHub did not answer for)."""
    lacking, names, unsaid = [], set(), []
    for n, slug in enumerate(slugs):
        name, ended = _named(c, gh, env, slug)
        if not ended:   # no answer in time: the next one would wait as long
            unsaid += slugs[n:]
            break
        if name is None:
            unsaid.append(slug)
        elif name:
            names.add(name.lower())
        else:
            lacking.append(slug)
    return lacking, names, unsaid


def _owner(slug: str) -> str:
    return slug.split("/")[0].lower()


def _due_owner(due: list[str], its: str, home: str, reads_mine: bool) -> str:
    """The owner this machine's token is to be made for: the registry's (``home``) when it is one of ``due``, the owners of
    the repos the token lacks, since no recipe leaves the registry out; else the token's own, ``its``, when it reads
    something of the machine's (``reads_mine``) or lacks only a line of its list; else the first due."""
    if home in due:
        return home
    return its if its and (reads_mine or its in due) else due[0]


def _advice(lacking: list[str], names: list[str], held: list[str], home: str, unnamed: int) -> tuple[str, str]:
    """(what to do about ``lacking``, the machine's repos the token does not read, when its list on GitHub is not enough,
    '' when it is; the condition on which that list is enough, '' for none). A fine-grained token covers one owner's
    repos: the owner of ``names``, all it reads. ``held`` are the machine's own among these, ``home`` the registry's own
    repo, ``unnamed`` how many of the machine's have no name to compare."""
    if not lacking:
        return "", ""
    shown = {_owner(r): r.split("/")[0] for r in reversed(lacking)}     # as the machine's remotes write it
    its = _owner(names[0]) if names else ""
    owner = _due_owner([_owner(r) for r in lacking], its, _owner(home), bool(held or unnamed))
    out = ", ".join(r for r in [*lacking, *held] if _owner(r) != owner)
    other = its not in ("", owner)
    said = f"it is for another owner's repos: make one whose resource owner is {shown[owner]}" if other else ""
    if out:
        said += (f"{'; ' if said else ''}a fine-grained token covers one owner's repos: {out} cannot be in "
                 f"{'that' if other else 'this'} one's list; take its project out of this machine's recipe, or its repo to "
                 "the same owner")
    return said, "" if its else f", if its resource owner is {shown[owner]}"


def _reach(c: Ctx, gh: str, env: Mapping[str, str],
           mine: tuple[list[str], int]) -> tuple[str, list[str], str, tuple[str, str]]:
    """(what the token reads beyond ``mine``, this machine's repos (:func:`github_repos`), '' for nothing; those of
    ``mine`` it does not read; why one or the other is not known, '' when both are; what to do about the second,
    :func:`_advice`). One call, one page: GitHub's list of
    the private repos the token reads, its length first, so that an answer cut short or of another shape is never an
    empty list. How many are others is said, never which. A repo of the machine's that cannot be named, or that GitHub did
    not answer for (renamed there, maybe), may be any one of the list. A public repo is read by any login: none is
    counted, not even one the token may write; so a repo of the machine's that the list lacks (the public engine, say) is
    asked for by its name."""
    rc, out, _, why = _ask_gh(c, gh, env, f"user/repos?visibility=private&per_page={_PAGE}", "--jq",
                              "arrays | length, .[].full_name")
    count, *names = out.splitlines() or [""]
    if rc != 0 or count != str(len(names)) or not all(_SLUG.fullmatch(n) for n in names):   # nothing of it is shown
        return "", [], why or f"GitHub did not say which private repos the token reads (exit {rc})", ("", "")
    (named, unnamed), full = mine, len(names) >= _PAGE
    there = {n.lower() for n in names}
    lacking, renamed, silent = _lacking(c, gh, env, [r for r in named if r.lower() not in there])
    unsaid = f"GitHub did not say whether the token reads {', '.join(silent)}" if silent else ""
    own = {r.lower() for r in named} | renamed
    extra, maybe = len([n for n in names if n.lower() not in own]), unnamed + len(silent)
    advice = _advice(lacking, names, [n for n in names if n.lower() in own], named[0] if named else "", unnamed)
    if extra > maybe:
        more = " or more" if full or maybe else ""
        return f"reads {extra - maybe}{more} private repo(s) that are not this machine's", lacking, unsaid, advice
    if extra:
        return "", lacking, unsaid or (
            f"the token reads {extra} private repo(s) that may be this machine's or not: {unnamed} of its own have no "
            "remote on github.com to tell them by; give each its URL there (git remote set-url origin URL)"), advice
    return "", lacking, unsaid or (
        f"the token reads {_PAGE} private repos or more: only the first {_PAGE} were compared" if full else ""), advice


def _login(c: Ctx, want: str, mine: tuple[list[str], int]) -> tuple[str, str, int | None, str, bool]:
    """(done, todo or unknown; what is said of it; gh's exit code; the environment's variable it comes from, '' for the
    login gh holds; whether it is the only one) of gh's login on this machine. gh takes a token of the environment first,
    and so does git; a timer may not have it: both are read, and the one with most to do is said."""
    gh = c.which("gh")
    if gh is None:
        return TODO, ("gh is not installed (" + ("cli.github.com" if c.windows else "stage 0 prints its install, no sudo: "
                                                 "docs/launch.md") + "); install it first, then"), None, "", True
    rows = [(*_held(c, gh, {k: v for k, v in c.env.items() if k not in GH_TOKENS}, "here", want, mine), "")]
    name = next((t for t in GH_TOKENS if c.env.get(t)), "")
    if name:
        c.logged = False   # the login git will use is this one
        rows = [r for r in rows if r[1] != NO_LOGIN]
        rows.append((*_held(c, gh, c.env, f"of {name}, set in this shell,", want, mine), name))
    return (*min(rows, key=lambda r: (TODO, UNKNOWN, DONE).index(r[0])), len(rows) == 1)


def _nobody(c: Ctx, gh: str, env: Mapping[str, str]) -> tuple[bool | None, str]:
    """(whether GitHub answers gh as nobody, None when it did not say; why). gh, holding a login that does not read,
    asks without one; ``rate_limit`` answers anybody, ``user`` refuses nobody (401), and alone (an app's token: 403). Its
    status alone is read: the rest is the account's."""
    rc, out, _, why = _ask_gh(c, gh, env, "-i", "user")
    status, headers = _headers(out)
    spent = status == 403 and headers.get("x-ratelimit-remaining") == "0"   # nobody's requests of the hour, maybe
    if status in (200, 401, 403) and not spent:
        return status == 401, ""
    return None, why or f"GitHub did not say whose the login is (exit {rc}" + (f", HTTP {status})" if status else ")")


def _held(c: Ctx, gh: str, env: Mapping[str, str], where: str, want: str,
          mine: tuple[list[str], int]) -> tuple[str, str, int | None]:
    """:func:`_login` for the login gh finds with ``env``, said to be ``where``, asked of GitHub itself: its status, two
    headers and, for a limited token, the lists of :func:`_reach` are read, never a credential.

    ``want`` is the kind it should be ('' when the recipe says none, and the system is not Windows, an owner's PC). A
    machine that should hold a token, and a Linux one that says nothing, is held to it: an account's login, a token that
    reads more than the machine's repos (``mine``) or not all of them, or one with no expiry is a gesture left."""
    rc, out, err, why = _ask_gh(c, gh, env, "-i", "rate_limit")
    status, headers = _headers(out)
    if rc is None:
        return UNKNOWN, why, None
    if status == 401 or "HTTP 401" in err:
        return TODO, f"GitHub refuses the login {where} (401: expired or revoked)", rc
    if status is None and (rc == 4 or "gh auth login" in err):
        return TODO, NO_LOGIN, rc
    if status != 200 or rc != 0:   # nothing of the answer is shown: it is another program's text
        return UNKNOWN, (f"gh did not say whether the login works (exit {rc}"
                         + (f", HTTP {status}" if status else "") + ")"), rc
    scoped = "x-oauth-scopes" in headers   # an account's login or a classic token; a fine-grained one has no scopes
    raw = headers.get("github-authentication-token-expiration", "")
    if not scoped and not raw:   # a token with no expiry, or nobody
        nobody, why = _nobody(c, gh, env)
        if nobody is None:
            return UNKNOWN, why, rc
        if nobody:
            return TODO, (f"gh asks GitHub without the login {where}, which it cannot read (its keyring, locked or not "
                          "reached from this session, say)"), rc
    c.logged = True
    said = _said_of_login(c, scoped, raw, want)
    if want == "login" or not want and not c.linux:
        return DONE, said, rc
    if scoped:
        return TODO, f"the login {where} reaches the whole account" + (
            "" if want else f" (your own PC? Say so: config.json hosts.{c.me}.github: login)"), rc
    others, lacking, why, (advice, provided) = _reach(c, gh, env, mine)
    lacks = f"does not read {', '.join(lacking)} (not in its list of repos, or no repo of that name)" if lacking else ""
    wrong = " and ".join(w for w in (others, lacks, "" if raw else "has no expiry") if w)
    if wrong:   # said together: one new token settles them all
        edit = "correcting" if others and lacks else "cutting" if others else "adding it to"
        more = "; ".join(w for w in (advice, why) if w) or (
            f"{edit} its list of repos on GitHub is enough{provided}" if raw else "")
        return TODO, f"the token {where} {wrong}" + (f" ({more})" if more else ""), rc
    return (UNKNOWN, why, rc) if why else (DONE, f"{said}; it reads no other private repo", rc)


def _said_of_login(c: Ctx, scoped: bool, raw: str, want: str) -> str:
    """What a working login is: its kind, its expiry (``raw``, GitHub's header), and the next one to make when near."""
    expires = _when(raw)
    kind = "the account's login" if scoped else "a limited token"
    line = kind + (f", until {expires.astimezone(timezone.utc):%Y-%m-%d}" if expires else
                   ", with an expiry this engine does not read" if raw else "" if scoped else ", with no expiry")
    if expires and expires - _now() <= SOON:
        line += f" ({max((expires - _now()).days, 0)} day(s) left: make the next one)"
    if not want and not c.linux:
        line += f" (hosts.{c.me}.github does not say which it should be; a limited token off your own PCs)"
    return line


def _now() -> datetime:
    from . import faults
    return faults.now()


def _claude(c: Ctx) -> Step:
    """Claude Code's own login on this machine. A machine the desktop app reaches over SSH holds the app's copy of the
    CLI and no login: the app's sessions bring theirs, so none is asked for there."""
    from . import probe
    if CLAUDE not in c.recipe.harnesses:
        return Step("claude", OWNER, SKIPPED, "Claude Code does not work on this machine (the recipe's harnesses)")
    found = c.which("claude")
    lent = probe._remote_claude() or (probe._desktop_claude() if c.windows else None)
    if not found and not lent:
        return Step("claude", OWNER, TODO, f"no claude CLI here: install Claude Code ({CLAUDE_SETUP}), then log in",
                    ["claude auth login"])
    state: dict = {}
    # claude writes its state file at its first run: with none, it never ran here, and the plan does not start it
    home = paths.projects_dir().parent
    if found and any(f.is_file() for f in (home / ".claude.json", home.parent / ".claude.json",
                                           home / ".credentials.json")):
        _, out, _, why = c.ask([found, "auth", "status"])
        if why:
            return Step("claude", OWNER, UNKNOWN, why)
        try:
            state = json.loads(out)
        except ValueError:
            state = {}
        if not isinstance(state, dict) or not isinstance(state.get("loggedIn"), bool):
            return Step("claude", OWNER, UNKNOWN, "claude auth status did not say whether it is logged in")
    if state.get("loggedIn") is not True:
        if lent:
            return Step("claude", OWNER, SKIPPED, "the desktop app's sessions bring their own login; claude auth login "
                        "only for a terminal or a run of this machine's own")
        return Step("claude", OWNER, TODO, "Claude Code is not logged in here", ["claude auth login"])
    try:
        until = datetime.fromisoformat(str(state.get("loginExpiresAt")).replace("Z", "+00:00"))
        left = until - _now()
    except (ValueError, TypeError):   # none (a key, an older claude), or a time of another shape
        return Step("claude", OWNER, DONE, "Claude Code is logged in")
    if left <= timedelta(0):
        return Step("claude", OWNER, TODO, f"the Claude login ended on {until:%Y-%m-%d}", ["claude auth login"])
    soon = f" ({left.days} day(s) left: claude auth login renews it)" if left < SOON else ""
    return Step("claude", OWNER, DONE, f"Claude Code is logged in, until about {until:%Y-%m-%d}{soon}")


def _installer(c: Ctx) -> list[str]:
    """The line that applies stage 1: the brain's own installer (config.json engine.installer), else the engine's."""
    from . import update
    own = update.installer(c.root)
    clone = None if own else _clone_of_engine(c)
    script = own or (clone / "packages" / "brain" / "installer" / "install.ps1" if clone else None)
    if script is None:
        return []
    shell = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass"] if c.windows else ["pwsh", "-NoProfile"]
    more = [] if own else ["-Personal", str(c.root)]
    plan = [*shell, "-File", str(script), *more]
    return [c.typed(plan), c.typed([*plan, "-Apply"])]


def _engine(c: Ctx) -> Step:
    from . import update
    pin = update.engine(c.root)[1]
    lag = update.lag(__version__, pin)
    if lag != "behind":
        return Step("engine", OWNER, DONE, f"engine {__version__}" + (f", pin {pin}" if pin else ", no pin"))
    how = "brain release apply" if update.declared_installer(c.root) else "brain update"
    return Step("engine", OWNER, TODO, f"engine {__version__} is behind this brain's pin {pin}", [how])


def plugin(c: Ctx) -> Path | None:
    """Where Claude Code holds the core plugin (its installed_plugins.json), None when it is not installed for the user
    or is turned off (settings.json ``enabledPlugins``)."""
    names = config.claude(c.cfg)
    key = f"{names['plugin']}@{names['marketplace']}"
    home = paths.projects_dir().parent
    try:
        rows = json.loads((home / "plugins" / "installed_plugins.json").read_text(encoding="utf-8"))["plugins"][key]
        where = [Path(r["installPath"]) for r in rows if r.get("scope", "user") == "user"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    try:
        on = json.loads((home / "settings.json").read_text(encoding="utf-8-sig")).get("enabledPlugins")
    except (OSError, ValueError, AttributeError):
        on = None
    if isinstance(on, dict) and on.get(key) is False:
        return None
    return next((p for p in where if (p / "hooks" / "inject-rules.sh").is_file()), None)


def _hooks(c: Ctx) -> Step:
    if CLAUDE not in c.recipe.harnesses:
        return Step("hooks", OWNER, SKIPPED, "Claude Code does not work on this machine (the recipe's harnesses)")
    names = config.claude(c.cfg)
    if plugin(c) is not None:
        return Step("hooks", OWNER, DONE, f"the plugin {names['plugin']} is installed with its hooks")
    lines = _installer(c)
    return Step("hooks", OWNER, TODO, f"the plugin {names['plugin']} is not installed, or turned off: the installer's "
                f"plan, read, then its -Apply (it changes ~/.claude{'' if lines else '; docs/install.md'}); then restart "
                "the sessions", lines)


def _identity(c: Ctx) -> Step:
    missing = []
    for key in ("user.name", "user.email"):
        rc, out, _, why = c.ask(["git", "config", "--global", key])
        if rc is None:
            return Step("git", OWNER, UNKNOWN, why)
        if rc != 0 or not out.strip():
            missing.append(key)
    if missing:
        return Step("git", OWNER, TODO, f"git has no {' nor '.join(missing)} here (your name on the commits): the line "
                    f"below{'' if c.windows else ', in bash,'} asks for them",
                    [TYPE_NAME_PWSH if c.windows else TYPE_NAME])
    return Step("git", OWNER, DONE, "git's identity is set")


def _seats(c: Ctx) -> list[Step]:
    from . import seat
    have = seat.declared()
    first = not have   # the first seat declared is the machine's default, the others never take it
    out = []
    for h in c.recipe.harnesses:
        mine = [s for s in have if s.harness == h]
        if mine:
            out.append(_declared_seat(c, h, mine, seat.beside_default(c.env, have) if h == CLAUDE else None))
            continue
        words = ["brain", "seat", "set", seat.ANY_ACCOUNT, *([] if h == CLAUDE else ["--harness", h]),
                 *(["--default"] if first else [])]
        first = False
        out.append(Step(f"seat:{h}", OWNER, TODO, f"no seat for {h}: the account it works on, by an alias of yours in "
                        f"place of {seat.ANY_ACCOUNT}, the @ included (never an e-mail address; as printed, it is refused)",
                        [c.typed(words), c.typed([*words, "--apply"])]))
    return out


def _declared_seat(c: Ctx, harness: str, mine: list, use) -> Step:
    """The step of a harness that has a seat. An account in use that another seat than the default keeps is a fact (one
    machine, two accounts); one that no seat keeps, beside a default that keeps another, is a gesture left."""
    said = use.said() if use else ""
    if use and use.unkept:
        return Step(f"seat:{harness}", OWNER, TODO, use.nobody().rstrip(":"),
                    [c.typed(use.words()), c.typed([*use.words(), "--apply"])])
    return Step(f"seat:{harness}", OWNER, DONE, ", ".join(map(str, mine)) + (f"; {said}" if said else ""))


def login_file(home: Path | None = None) -> Path:
    """The file a login shell reads, where the scheduled runs (``bash -lc``) find their variables."""
    home = home or Path.home()
    return next((home / n for n in (".bash_profile", ".bash_login") if (home / n).exists()), home / ".profile")


def _set_names(c: Ctx, names: list[str]) -> tuple[set[str], str]:
    """(those of ``names`` the scheduled runs find set, why it is not known): the names alone, never a value. POSIX:
    a login shell is asked, as a timer starts one; Windows: this process and the user's environment."""
    names = [n for n in names if ENV_NAME.fullmatch(n)]
    if c.windows:
        return {n for n in names if c.env.get(n) or _user_env(n)}, ""
    # printenv: what the timer's program gets, so a variable set without export is not one
    script = 'for n in "$@"; do [ -z "$(printenv "$n")" ] || printf "set:%s\\n" "$n"; done'
    clean = {k: v for k, v in c.env.items() if k not in names}   # what the login shell itself sets, not this one
    rc, out, _, why = c.ask(["bash", "-lc", script, "brain", *names], env=clean)
    if rc != 0:
        return set(), why or f"the login shell ended with {rc}"
    return {ln[4:] for ln in out.splitlines() if ln.startswith("set:")} & set(names), ""


def _user_env(name: str) -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return bool(winreg.QueryValueEx(k, name)[0])
    except (ImportError, OSError):
        return False


def _topic(c: Ctx) -> Step:
    """The notification channels' variables (an ntfy topic): set where the scheduled alerts pass reads them."""
    from . import notify
    if not c.recipe.schedules:
        return Step("topic", OWNER, SKIPPED, "no scheduled pass notifies from this machine")
    try:
        registry = projects.load(c.root)
        routes = [notify.config(p, registry) for p in registry.values()]
    except (notify.NotifyError, OSError, ValueError) as exc:
        return Step("topic", OWNER, UNKNOWN, f"the registry's notify: does not read: {exc}")
    used = {n: cfg.channels[n] for cfg in routes for r in cfg.levels.values() for n in r.channels if n in cfg.channels}
    names = sorted({v for ch in used.values() for v in ch.env_names()})
    if not names:
        return Step("topic", OWNER, SKIPPED, "the registry routes no notification that needs a variable")
    found, why = _set_names(c, names)
    if why:
        return Step("topic", OWNER, UNKNOWN, why)
    env = {n: "set" for n in found}
    lacking = sorted({v for cfg in routes for level in cfg.levels for v in notify.unset(cfg, level, env)})
    if not lacking:
        return Step("topic", OWNER, DONE, "a notification channel has its variables set (never shown)")
    channel = next(n for n, ch in used.items() if set(ch.env_names()) & set(lacking))
    where = ("your user environment" if c.windows else
             f"{login_file().name} (what a timer's login shell reads), with export")
    edit = [] if c.windows else [f"${{EDITOR:-nano}} {shlex.quote(str(login_file()))}"]
    return Step("topic", OWNER, TODO, f"{', '.join('$' + v for v in lacking)} not set: the alerts pass would send "
                f"nothing; a value you add yourself to {where}, the first command says how",
                [c.typed(["brain", "notify", "setup", channel]), *edit])


# --- the brain's own steps ---

def _profile(c: Ctx) -> Step:
    from . import tiers
    want = c.recipe.profile
    if want is None:
        return Step("profile", BRAIN, DONE, f"{tiers.label(tiers.choice(c.root))}: the recipe names none")
    reg, _ = tiers.registry(c.root)
    now = tiers.choice(c.root)
    base = want.get("base", tiers.BUILT_IN)
    comps = tiers.expand({str(k): bool(v) for k, v in (want.get("components") or {}).items()}, now.groups)
    target = tiers.Choice(base, comps, "recipe", now.machine, groups=now.groups)
    unknown = sorted(k for k in comps if k not in reg)
    if unknown:
        return Step("profile", BRAIN, FAILED, f"the recipe's profile names {', '.join(unknown)}: no capability, stack or "
                    "module of that name (brain profile list)")
    if tiers.active(reg, now)[0] == tiers.active(reg, target)[0]:
        lacks = sorted(_extras_missing(reg, tiers.active(reg, now)[0]))
        if lacks:   # what the profile adds is the installer's to install
            return Step("profile", OWNER, TODO, f"{tiers.label(now)}: {', '.join(lacks)} not installed yet: the "
                        "installer's plan, read, then its -Apply", _installer(c))
        return Step("profile", BRAIN, DONE, tiers.label(now))

    def apply() -> tuple[int, str]:
        try:
            new = tiers.plan(reg, now, base, [k for k, v in comps.items() if v], [k for k, v in comps.items() if not v],
                             None)
        except tiers.TierError as exc:
            return 1, str(exc)
        return 0, f"written to {tiers.write(new)[0].as_posix()}; the installer's -Apply installs what it adds"

    words = ["brain", "profile", "set", base, *(w for k, v in comps.items() for w in ("--with" if v else "--without", k))]
    return Step("profile", BRAIN, TODO, f"{tiers.label(now)}: this machine's own profile.json differs from its recipe",
                [c.typed(words)], run=apply)


def _extras_missing(reg: dict, on: set[str]) -> set[str]:
    """The capabilities of ``on`` whose pip extra's module does not import here."""
    from . import probe
    return {e for e in on if reg[e].pip and not all(probe._module(r) for r in reg[e].requires if r in probe.MODULES)}


def _clones(c: Ctx) -> Step:
    """The checkouts the machine holds, each with the pre-push hook that keeps ``main`` to pull requests, whatever the
    harness: a clone made here gets it at once, one that lacks it is to do."""
    from . import launchclones, projectclone as pc
    # the same plan as this step's: with no projects in the recipe, brain projects clone alone plans the whole registry
    own = sorted(_registry(c.root)[1])
    plan_cmd = ["brain projects clone" + (f" --project {own[0]}" if pc.held(c.cfg.data, c.me) is None and own else "")]
    try:
        plan = pc.plan(c.root, cfg_data=c.cfg.data, names=list(c.recipe.projects))
    except pc.RootError as exc:
        return Step("clones", BRAIN, FAILED, str(exc), plan_cmd)
    if plan.registry is None:
        return Step("clones", BRAIN, SKIPPED, "no project registry")
    if plan.misplaced:
        return Step("clones", BRAIN, FAILED, plan.misplaced, plan_cmd)
    todo = [t for t in plan.targets if t.state == pc.CLONE]
    # a target that cannot be cloned and is not where the registry says: the machine does not hold what it should
    lost = [t for t in plan.targets if t.state == pc.SKIPPED and not launchclones.where(plan, t).exists()]
    said = f"; cannot be cloned: {', '.join(f'{t.rel} ({t.note})' for t in lost)}" if lost else ""
    bare, left = launchclones.unhooked(plan)
    if lost and not todo and not bare:
        return Step("clones", BRAIN, FAILED, said[2:], plan_cmd)
    said += "".join(f"; {x}" for x in left)
    if not todo and not bare:
        dead = launchclones.dead_links(plan)
        if dead:   # the link is the owner's, and nothing is written through it
            words = ["brain", "prepush", "install", *(w for p in dead for w in ("--repo", p.repo)), "--apply"]
            return Step("clones", OWNER, TODO, f"a pre-push hook that leads nowhere, to take out before the brain's is "
                        f"written{said}",   # a line for each: PowerShell's rm takes one path
                        [*(c.typed(["rm", str(Path(p.file))]) for p in dead), c.typed(words)])
        engine = launchclones.own_setup(c.root, c.cfg, plan)
        if engine is not None:
            return Step("clones", OWNER, TODO, f"{engine.name} was cloned after your brain's own installer ran, which sets "
                        f"up the checkouts it finds: its plan, read, then its -Apply{said}", _installer(c))
        return Step("clones", BRAIN, DONE, f"{plan.count(pc.HERE)} checkout(s) in {plan.root.path.as_posix()}{said}")
    line = "; ".join(x for x in (
        f"to clone into {plan.root.path.as_posix()}: {', '.join(t.rel for t in todo)}" if todo else "",
        f"the pre-push hook to write in {', '.join(rel for rel, _ in bare)}" if bare else "") if x) + said
    if bare:   # the plan, then what writes it
        words = ["brain", "prepush", "install", *(w for _, p in bare for w in ("--repo", p.repo))]
        plan_cmd = [*(plan_cmd if todo else []), c.typed(words), c.typed([*words, "--apply"])]
    waits = not c.logged and any(t.remote.startswith("https://github.com/") for t in todo)
    if waits:
        line += "; the clones come after the GitHub login"
        if not bare:
            return Step("clones", BRAIN, WAITS, line, plan_cmd)

    def apply() -> tuple[int, str]:
        rows = [] if waits else pc.apply(plan)   # the checkouts that are here need no login for their hook
        rc, hooks = launchclones.write_hooks(plan)   # after a clone that failed too: the others are here
        return (1 if any(not r["done"] for r in rows) else rc), "; ".join(
            [*(f"{r['rel']}: {r['line']}" for r in rows), *hooks])

    return Step("clones", BRAIN, TODO, line, plan_cmd, run=apply)


def _schedules(c: Ctx) -> Step:
    from . import schedule
    cmd = ["brain schedule install"]
    registry = projects.load(c.root)
    try:
        declared = schedule.declared(registry)
    except schedule.ScheduleError as exc:
        return Step("schedules", BRAIN, FAILED, str(exc), cmd)
    live = [s.name for s in declared if s.here(c.me)]
    linger = c.states.get("linger")
    if live and (not c.manager or linger is not None and linger.state == UNKNOWN):
        return Step("schedules", BRAIN, WAITS, "the lingering session or systemd's user manager could not be read in this "
                    "shell (the linger step)", cmd)
    sys_ = schedule.system()
    there, gone = schedule.stranded(sys_)
    if there or gone:
        return _from_crontab(c, registry, there, gone)
    steps = schedule.plan(declared, c.me, sys_, unread=schedule.absent(registry, c.me))
    known = schedule.installed()   # a task there and not recorded (a run cut before its record): recorded by the apply
    todo = [s for s in steps if s.action in ("create", "update", "remove") or s.action == "same" and s.name not in known]
    notes = [s.line for s in steps if s.action == "note" and s.name]   # a note with no name is the lingering's
    left = [n for n in sorted(known) if n not in live] if sys_ is None else []
    if left:   # nothing can remove them from here
        notes.append(f"no scheduler answers in this shell: {', '.join(left)} still installed, and not to run here")
    if todo:
        def apply() -> tuple[int, str]:
            rc, text = _quiet(lambda: schedule.install(registry, True, here=c.me))
            return rc, text
        return Step("schedules", BRAIN, TODO, "; ".join(
            f"{'record' if s.action == 'same' else s.action} {s.name}" for s in todo), cmd, run=apply)
    if notes:
        return Step("schedules", BRAIN, UNKNOWN, "; ".join(notes), cmd)
    off = "" if c.recipe.schedules else " (the recipe: schedules off)"
    return Step("schedules", BRAIN, DONE, (", ".join(live) or "none declared for this machine") + off)


def _from_crontab(c: Ctx, registry: Mapping[str, projects.Project], there: list[str], gone: list[str]) -> Step:
    """Tasks a run in a shell without systemd's user manager put in the crontab, while the manager answers now: their
    lines are the owner's to take out (the crontab is theirs), then the apply forgets them and installs the timers.
    Never both at once, so that no task runs twice."""
    from . import schedule
    if there:
        lines = " ".join(f"-e '{schedule.CRON_TAG}{n}$'" for n in there)   # a name holds [a-z0-9-] alone
        return Step("schedules", OWNER, TODO, f"{', '.join(there)} in your crontab, put there from a shell without "
                    "systemd's user manager, which answers now: take these lines out, then brain launch --apply installs "
                    "what should run here (your crontab as it was stays in ~/crontab.before)",
                    # never a pipe into crontab: it would install what is left of a run that failed halfway, an empty
                    # crontab. grep answers 1 when no other line is left, 2 on an error; -a: a line may not be UTF-8
                    ["(umask 077; crontab -l > ~/crontab.before && { grep -av " + lines + " ~/crontab.before "
                     "> ~/crontab.after; [ $? -le 1 ]; } && crontab ~/crontab.after)"])

    def apply() -> tuple[int, str]:
        schedule.forget(gone)
        return _quiet(lambda: schedule.install(registry, True, here=c.me))

    return Step("schedules", BRAIN, TODO, "; ".join(f"move {n}" for n in gone), ["brain schedule install"], run=apply)


def _quiet(fn: Callable[[], int]) -> tuple[int, str]:
    """(the exit code of a command run in this process, what it printed): its lines go in the step, not on stdout."""
    import contextlib
    import io
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        rc = fn()
    return rc, "; ".join(ln.strip() for ln in out.getvalue().splitlines() if ln.strip())


def _program(c: Ctx, argv: tuple[str, ...], cwd: Path) -> list[str]:
    """``argv`` with its program found: a path from the project's root when it names one, else on the PATH (a .cmd
    launcher on Windows, which a bare name does not start)."""
    head = argv[0]
    if "/" in head or "\\" in head:
        local = cwd / head
        return [str(local) if local.is_file() else head, *argv[1:]]
    return [c.which(head) or head, *argv[1:]]


def _installs(c: Ctx) -> list[Step]:
    registry = projects.load(c.root) if c.recipe.install else {}
    return [_one_install(c, i, registry) for i in c.recipe.install]


def _one_install(c: Ctx, i: Install, registry: Mapping[str, projects.Project]) -> Step:
    name, about = f"install:{i.name}", f" ({i.about})" if i.about else ""
    p = registry.get(i.project)
    root = Path(p.root) if p is not None else None
    if root is None or not root.is_dir():
        return Step(name, BRAIN, WAITS, f"{i.project}'s checkout is not here yet{about}")
    shown = [c.typed(["cd", str(root)]), c.typed(i.argv)]
    if c.session:
        return Step(name, BRAIN, UNKNOWN, f"not read from an agent's session{about}: {i.project}'s own command, whose "
                    "plan the first two lines print", shown)
    # what the project's command prints is never shown nor kept: it may name a secret (an URL, a key)
    rc, out, _, why = c.ask(_program(c, i.argv, root), timeout=PLAN_S, cwd=root)
    if rc and c.left("linger"):   # a plan may refuse for want of the lingering session: the step before it says so
        return Step(name, BRAIN, WAITS, f"{i.project}'s command{about} comes after the lingering session (its plan: exit "
                    f"{rc})", shown, rc)
    if rc is None or rc != 0:
        return Step(name, BRAIN, FAILED, f"its plan did not run{about}: {why or f'exit {rc}'}; the lines below say why",
                    shown, rc)
    if re.search(i.expect, out.replace("\r\n", "\n"), re.M):
        return Step(name, BRAIN, DONE, f"{i.project}: nothing to do{about}", rc=rc)
    if c.left("linger"):
        return Step(name, BRAIN, WAITS, f"{i.project}'s command{about} comes after the lingering session", shown)

    def apply() -> tuple[int, str]:
        code, _, _, w = c.ask([*_program(c, i.argv, root), *i.apply], timeout=APPLY_S, cwd=root)
        return (1, w) if code is None else (code, f"exit {code}" + (
            f"; {c.typed([*i.argv, *i.apply])} in {root} says why" if code else ""))

    return Step(name, BRAIN, TODO, f"{i.project}'s command{about}; its plan, to read first", shown, rc, apply)


# --- the checks ---

def _bash(c: Ctx) -> str | None:
    """The bash Claude Code runs the hooks with: Git Bash on Windows, never WSL's in System32."""
    found = c.which("bash")
    if not c.windows or (found and "system32" not in found.lower() and "windowsapps" not in found.lower()):
        return found
    git = c.which("git")
    near = [Path(git).parents[1] / d / "bash.exe" for d in ("bin", "usr/bin")] if git else []
    return next((str(p) for p in near if p.is_file()), None)


def _rules(c: Ctx) -> Step:
    """The rules a session starts with: the installed plugin's own SessionStart hook, run as Claude Code runs it."""
    from . import compiled, floor
    if CLAUDE not in c.recipe.harnesses:
        return Step("rules", CHECK, SKIPPED, "Claude Code does not work on this machine (the recipe's harnesses)")
    home = plugin(c)
    if home is None:
        return Step("rules", CHECK, WAITS, "after the plugin's install")
    bash = _bash(c)
    if bash is None:
        return Step("rules", CHECK, FAILED, "no bash here: the hooks run under it")
    env = {**c.env, "CLAUDE_PLUGIN_ROOT": str(home), "BRAIN_SELFTIME": "0"}
    rc, out, _, why = c.ask([bash, (home / "hooks" / "inject-rules.sh").as_posix(), "SessionStart"], env=env)
    if rc is None:
        return Step("rules", CHECK, UNKNOWN, why)
    try:
        text = json.loads(out)["hookSpecificOutput"]["additionalContext"]
    except (ValueError, KeyError, TypeError):
        text = None
    if rc != 0 or not isinstance(text, str) or not text.strip():
        return Step("rules", CHECK, FAILED, f"the plugin's hook gave no rules (exit {rc})", rc=rc)
    first = _first_line(config.rules_files(c.cfg))
    whole = not compiled.settings(c.cfg).on and not floor.settings(c.cfg.data)["only"]
    if whole and first and first not in text:
        return Step("rules", CHECK, FAILED, "the plugin's hook gave other rules than config.json's: the installer's "
                    "-Apply, then restart the sessions", _installer(c), rc)
    return Step("rules", CHECK, DONE, f"a session starts with the rules ({len(text)} characters)", rc=rc)


def _first_line(files: list[Path]) -> str:
    for f in files:
        try:
            text = f.read_text(encoding="utf-8-sig", errors="replace").replace("\t", " ")
        except OSError:
            continue
        line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        if line:
            return line
    return ""


def _doctor(c: Ctx) -> Step:
    """brain doctor's errors and warnings; a plan reads the registry of capabilities alone (the doctor keeps its
    facts, and a plan writes nothing)."""
    from . import tiers
    if not c.applied:
        errors, warnings = tiers.registry(c.root)[1], []
    else:
        prof = tiers.doctor(c.root, quick=True)["brain"]["profile"]
        errors, warnings = prof["errors"], prof["warnings"]
    if errors:
        return Step("doctor", CHECK, FAILED, f"{len(errors)} error(s): {errors[0]}", ["brain doctor"])
    more = f", {len(warnings)} warning(s): brain doctor shows them" if warnings else ""
    return Step("doctor", CHECK, DONE, f"brain doctor: no error{more}")


# --- the reading, then the apply ---

OWNERS = (_declared, _tools, _linger, _github, _claude, _engine, _hooks, _identity, _seats, _topic)
BRAINS = (_profile, _clones, _schedules, _installs)
CHECKS = (_rules, _doctor)


def _read(c: Ctx, readers) -> list[Step]:
    out: list[Step] = []
    for fn in readers:
        try:
            got = fn(c)
        except Exception as exc:  # noqa: BLE001 - one step that breaks never takes the others, nor the report, with it
            who = OWNER if fn in OWNERS else BRAIN if fn in BRAINS else CHECK
            got = Step(fn.__name__.strip("_"), who, UNKNOWN, f"could not be read ({type(exc).__name__})")
        for s in got if isinstance(got, list) else [got]:
            c.states[s.name] = s
            out.append(s)
    return out


def read(c: Ctx) -> list[Step]:
    """Every step as the machine is now, in order."""
    c.states.clear()
    return _read(c, (*OWNERS, *BRAINS, *CHECKS))


def refusal(c: Ctx) -> str:
    """Why ``--apply`` does not run here, '' when it does: an agent's session, a machine whose identity is in doubt."""
    if c.session:
        return f"{c.session}; {config.name_of()} runs it in their own terminal: brain launch --apply"
    doubt = machine.in_doubt(c.cfg.data)
    return f"this machine's identity is in doubt: {doubt}" if doubt else ""


def apply(c: Ctx, say: Callable[[str], object] = lambda line: None) -> list[Step]:
    """The brain's steps run in order, each read just before it is (a step may open the next), then every step read
    again: what that second reading says. A step that failed is said failed, whatever the reading after it finds to
    do; the next one goes on."""
    c.states.clear()
    _read(c, OWNERS)
    failed: dict[str, tuple[int, str]] = {}
    ran: set[str] = set()
    for fn in BRAINS:
        for s in _read(c, (fn,)):
            if s.state != TODO or s.run is None:
                continue
            say(f"{'run':<8} {s.name}: {s.line}")
            ran.add(s.name)
            try:
                rc, text = s.run()
            except Exception as exc:  # noqa: BLE001 - said on its step; the next one goes on
                rc, text = 1, f"stopped by {type(exc).__name__}"
            say(f"{'done' if rc == 0 else 'failed':<8} {s.name}: {text}")
            if rc != 0:
                failed[s.name] = (rc, text)
    c.applied = True
    out = read(c)
    for s in out:
        if s.name in failed and s.state != DONE:
            s.state, (s.rc, why) = FAILED, failed[s.name]
            s.line = f"{s.line}: {why}"
        elif s.name in ran and s.who == BRAIN and s.state == TODO:   # it ran, ended well, and is still to do
            s.state, s.line = FAILED, f"applied, and still to do: {s.line}"
    return out


def quota(now: datetime | None = None) -> str:
    """The quota's state on this machine's account, so that no machine is launched to relieve an account at its limit."""
    from . import governor
    try:
        windows = governor.quota_now(now or _now(), governor.DEFAULTS)["windows"]
    except (OSError, ValueError, KeyError, TypeError):
        windows = {}
    if not windows:
        return "no reading on this machine (brain usage quota --observe PCT notes one)"
    return ", ".join(f"{w} {v['pct']:g} % (resets {v['resets'][:16].replace('T', ' ')} UTC)" for w, v in windows.items())


def report(c: Ctx, steps: list[Step], mode: str, started: str, refused: str = "") -> dict:
    """The run as a lifecycle.report/v1 document: the machine is the brick, its version the engine's."""
    from . import update
    pin = update.version_of(update.engine(c.root)[1] or "")
    rep = lifecycle.report(BRICK, VERB, mode=mode, machine=c.me, started=started, finished=lifecycle.stamp(),
                           from_=__version__, to=__version__, desired=".".join(map(str, pin)) if pin else None,
                           steps=[s.row() for s in steps], refused=refused or None)
    return {**rep, "item": c.recipe.item or None}


def report_file() -> Path:
    return paths.brain_home() / "launch" / "report.json"


def save(rep: dict) -> str:
    """The report kept for brain queue; '' or why it is not."""
    from . import stateio
    try:
        stateio.write_atomic(report_file(), json.dumps(rep, ensure_ascii=False, indent=1) + "\n")
    except OSError as exc:
        return f"the report is not kept ({type(exc).__name__}): brain queue does not list what is left"
    return ""


def left() -> dict:
    """{machine, item, at, steps} of the last apply's gestures the owner still has to do, for brain queue; {} when
    there is none, the report does not read, or it is another machine's (a copied home)."""
    try:
        rep = lifecycle.read(json.loads(report_file().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}
    if rep["machine"] != machine.name():
        return {}
    rows = [s for s in rep["steps"] if s.get("who") == OWNER and s.get("state") == TODO]
    return {"machine": rep["machine"], "item": rep.get("item") or "", "at": rep["finished"],
            "steps": rows} if rows else {}


def blocker(c: Ctx, steps: list[Step]) -> str:
    """The line that records the gestures left on the machine's launch item (its recipe's ``item``), '' when the recipe
    names none or nothing is left: for a pull request of the personal brain, never written from here."""
    todo = [s for s in steps if s.who == OWNER and s.state == TODO]
    if not c.recipe.item or not todo:
        return ""
    text = f"on {c.me}, in their own terminal: " + "; ".join(
        f"({n}) {s.name}" + (f": {', then '.join(s.commands)}" if s.commands else "") for n, s in enumerate(todo, 1))
    return c.typed(["brain", "item", "set", c.recipe.item, f"external_blocker={text}; then brain launch --apply"])


TITLES = {OWNER: "Yours, in order (each typed by you, on this machine)", BRAIN: "The brain's (brain launch --apply)",
          CHECK: "Checked"}


def render(c: Ctx, steps: list[Step], *, applied: bool = False) -> list[str]:
    out = [f"machine  {c.me}: engine {__version__}, personal brain {c.root.as_posix()}", f"quota    {quota()}"]
    for who, title in TITLES.items():
        out += ["", title]
        for s in steps:
            if s.who != who:
                continue
            out.append(f"  {s.state:<8} {s.name}: {s.line}")
            if s.state not in (DONE, SKIPPED):
                out += [f"           {cmd}" for cmd in s.commands]
    counts = {who: sum(1 for s in steps if s.who == who and s.state in (TODO, WAITS)) for who in TITLES}
    failed, unread = ([s.name for s in steps if s.state == state] for state in (FAILED, UNKNOWN))
    out.append("")
    if not any(counts.values()) and not failed and not unread:
        return [*out, "settled  nothing left to do on this machine"]
    # a step that failed is never counted with those to do: the two do not call for the same thing
    out.append(f"left     to do: {counts[OWNER]} of yours, {counts[BRAIN]} of the brain's, {counts[CHECK]} check(s)"
               + (f"; {len(failed)} failed: {', '.join(failed)}" if failed else "")
               + (f"; not read: {', '.join(unread)}" if unread else "")
               + ("" if applied else "; nothing was changed"))
    if failed:
        out.append(f"next     read above why {', '.join(failed)} failed, and settle it"
                   + ("; your gestures above" if counts[OWNER] else "") + "; then brain launch again")
    elif counts[OWNER]:
        out.append("next     your gestures above, then brain launch --apply in your own terminal")
    elif counts[BRAIN]:
        out.append("next     brain launch --apply in your own terminal" + (" again" if applied else ""))
    elif unread:
        out.append("next     brain launch again, which reads what did not answer")
    line = blocker(c, steps)
    if line:
        out.append(f"record   {line}")
    return out


def main(root: Path | None, *, do: bool = False, as_json: bool = False, ctx: Ctx | None = None) -> int:
    """``brain launch [--apply] [--json]``: 0 done or nothing to do (gestures may be left: the report's ``partial``),
    1 when a step failed, 2 refused, nothing changed."""
    started = lifecycle.stamp()
    mode = lifecycle.APPLY if do else lifecycle.PLAN
    try:
        c = ctx or context(root)
    except RecipeError as exc:
        if as_json:
            print(json.dumps(lifecycle.report(BRICK, VERB, mode=mode, machine=machine.name(), started=started,
                                              finished=lifecycle.stamp(), steps=[], refused=str(exc)),
                             ensure_ascii=False, indent=1))
        print(f"brain launch: {exc}", file=sys.stderr)
        return lifecycle.REFUSED
    why = refusal(c) if do else ""
    if do and not why:
        steps = apply(c, lambda line: print(line, file=sys.stderr if as_json else sys.stdout, flush=True))
    else:
        steps = read(c)
    rep = report(c, steps, mode, started, why)
    unsaved = save(rep) if do and not why else ""
    if as_json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print("\n".join(render(c, steps, applied=do and not why)))
    for text in (f"--apply refused: {why}" if why else "", unsaved):
        if text:
            print(f"brain launch: {text}", file=sys.stderr)
    return lifecycle.exit_code(rep)
