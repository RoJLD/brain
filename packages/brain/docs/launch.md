# Launching a machine: the preflight, the installer, `brain launch`

Launching a workspace on a machine (a server, an SSH host, a container to work in, a second PC) goes in three stages,
each a plan first, each run on the machine it launches:

| Stage | Command | What it does |
|---|---|---|
| 0 | `sh packages/brain/installer/preflight.sh` | what the machine lacks, with the command for each, and the owner's gestures; changes nothing (below) |
| 1 | `packages/brain/installer/install.ps1`, or your brain's own installer | the `brain` command, the plugin and its hooks: the plan, then `-Apply` ([docs/install.md](../../../docs/install.md)) |
| 2 | `brain launch` | settles the machine from its recipe: the gestures left, the clones, the schedules, the projects' own installs, the checks: the plan, then `--apply` (« Stage 2 » below) |

## Stage 0, the preflight

(`wi-brain-launch-preflight`; the script is `installer/preflight.sh`, its tests `tests/test_preflight.py` and
`tests/preflight_containers.sh`.)

Stage 0 comes first because it cannot rely on the engine it
prepares: a POSIX script that needs nothing but a shell. It says what the machine lacks with the command for each,
prints the owner's gestures in the order they are done, and **changes nothing**: it never runs `sudo`, never
downloads, never writes a file. Run it on the machine it checks, as the user who will work there.

## The first start: `start.sh`

A new machine cannot clone your brain, a private repo, before the GitHub login, and `gh` may not be there to do it. The
engine is public, so git alone starts everything:

```sh
{ [ -d ~/brain-engine/.git ] || git clone -n https://github.com/RoJLD/brain.git ~/brain-engine; } && git -C ~/brain-engine checkout -q vX.Y.Z
sh ~/brain-engine/packages/brain/installer/start.sh --repo OWNER/REPO            # the plan
sh ~/brain-engine/packages/brain/installer/start.sh --repo OWNER/REPO --apply
```

**On a server or a container, a limited token comes before `--apply`.** `gh`'s own login, in your browser, gives the
machine your whole account. The plan numbers what to paste, one line at a time: the root line, the home installs, the
PATH, the line that asks for the token (« The GitHub token » below), then `--apply`, which finds that login done. It
says the same again just before it opens the browser: Ctrl-C there, then the lines it prints. Where `gh` is missing and
has no home install (another system or processor), the plan says so first: it is your package manager's.

(`git clone -n`, then the checkout: `git clone --branch` of a signed tag warns that it « is not a commit », which reads as
a failure and is none. After a tag mistyped, the same line with the right one is enough.)

`--apply` does, in order, and stops at the first failure:

1. the user-home installs the preflight prints (PowerShell, `gh`), run as printed: the pins stay in `preflight.sh`;
2. `gh auth login` in your browser, when `gh` is not logged in, then `gh auth setup-git`: for your own PC. A login already
   there is taken as it is, a wide one too: `brain launch` says it afterwards;
3. your brain's clone, into `--personal DIR` (default `~/REPO`); a clone already there is left as it is;
4. the engine's tag, verified against your brain's `allowed_signers` as the installer does: only an SSH signature by one
   of those keys passes, on a tag object that names the tag itself. Anything else stops it: another key, no signature, an
   OpenPGP or X.509 signature your keyring knows, another tag's object under this name. Several release tags on that
   commit are each checked. A check that cannot run (no `ssh-keygen`, no keys, not at a tag) is a `warn` line;
5. `claude auth login` in your browser, when Claude Code is there and not logged in, or its login ended. Without Claude Code, or if that
   login does not end, it is a `warn` line: nothing else waits for it. Where the desktop app brings its own copy, no
   login is asked for;
6. the preflight again, with what is left to you: the root line, then the installer's plan and its `-Apply`; before it,
   the line that puts `~/.local/bin` on your shell's PATH, when it is not there yet.

It never runs `sudo` nor the installer, and takes no secret: `gh` and `claude` do their own login. Run it again
after a stop: what is done is skipped. The preflight itself still changes nothing.

## Get it and run it

With git, from a clone of the engine at its tag (verify the tag first, with your brain's `allowed_signers` or a copy
of the one the engine publishes: [SECURITY.md](../../../SECURITY.md), « Verifying a release »):

```sh
{ [ -d ~/brain-engine/.git ] || git clone -n https://github.com/RoJLD/brain.git ~/brain-engine; } && git -C ~/brain-engine checkout -q vX.Y.Z
sh ~/brain-engine/packages/brain/installer/preflight.sh
```

Without git, the one file at the tag, read before it runs (it is short, and it only prints):

```sh
curl -fsSLO https://raw.githubusercontent.com/RoJLD/brain/vX.Y.Z/packages/brain/installer/preflight.sh
less preflight.sh
sh preflight.sh --tag vX.Y.Z
```

| Option | What it does |
|---|---|
| `--tag TAG` | the engine's tag the installer lines name; default: the version of the checkout it runs from, else `vX.Y.Z` |
| `--engine-dir DIR` | the engine's clone; default: the checkout it runs from, else `~/brain-engine` |
| `--personal DIR` | your brain's folder on this machine: the installer lines carry `-Personal DIR`, the tag is verified against its `allowed_signers`, and a missing folder gets its clone line |
| `--machine NAME` | the name `BRAIN_MACHINE` gets (letters, digits, `.`, `_`, `-`); default: the host name |

Exit 0 when nothing required is missing (gestures may be left), 1 when a required tool is missing, 2 on a usage error.
Run it again after each step: what is done turns `ok` and `[done]`.

## What it checks

| Tool | Required | When it is missing |
|---|---|---|
| `bash` | yes: the Claude Code hooks run under it | the root line |
| `git` | yes | the root line |
| `python3` 3.10 or later, with `venv` and `ensurepip` | yes: the command's venv | the root line (`python3-venv` on Debian and Ubuntu); an older Python is said, not patched; uv's Python (`uv python install 3.12`) is enough |
| `pwsh` | yes: the installer's language | PowerShell in your home, no sudo (x86_64, arm64; musl on Alpine) |
| ICU (`libicuuc`) | yes, for `pwsh`: it does not start without it | the root line (`libicu-dev` on Debian and Ubuntu, `libicu` on Fedora and openSUSE, `icu-libs` on Alpine, `icu` on Arch) |
| `gh` | no: the GitHub login and the PRs | `gh` in your home, no sudo |
| `curl` (or `wget`), `tar` | for the home installs | the root line |
| `claude` | no: the installer's Claude Code steps | found on the PATH, in `~/.local/bin`, or where the desktop app's remote mode puts its CLI (`~/.claude/remote/ccd-cli/<version>` or `<version>-<build id>`: the newest runnable one, then passed to the installer as `-Claude`, which wins over a `config.json` `hosts.<name>.tools.claude` entry: drop it from the command to let the entry choose) |
| the scheduler | for the alerts pass | lingering off joins the root line (`loginctl enable-linger`; read from systemd's own file when the user has no logind session, after `su -`); without a user systemd, the crontab (`cron`, `cronie`) |
| a restart that waits | no | said, with the packages that ask for it (Debian's and Ubuntu's `reboot-required`): later, it cuts the sessions the machine holds |
| `/tmp` in memory (tmpfs) | no | said, with its size: what fills it takes the machine's memory |
| `~/.local/bin` on the PATH | where the command and the home installs land | said; most distributions' `~/.profile` adds it at the next login once it exists |

The package names follow the package manager it finds: `apt-get`, `dnf` or `yum`, `zypper`, `apk`, `pacman`; with
none of them it lists the packages in a sentence, not a command. As root the line runs as is; otherwise through
`sudo`, else `su -c`.

It starts none of the tools it looks at but `git` (`--version`, `config --global`), `python3` (isolated, `-I`, from
`/`: no module of the current folder runs) and, when no such `python3` is there, `uv python find` (no download, no
cache) and the Python it names (and `df`, for `/tmp`'s size). `pwsh` and `gh` are never started, because both write into the home at
their first run (PowerShell its caches and a report of its start to its vendor, `gh` a device id): their versions
are read from the folders they are installed in, the GitHub login from `gh`'s `hosts.yml` (or a token in the
environment). A relative `--personal` or `--engine-dir` is made absolute, so that the printed lines mean the same
from any folder (`git -C` would otherwise read it inside the engine's clone).

## What it prints

1. **As root, once: one line for all.** Every system package, then the lingering of the alerts pass, in one
   `sudo sh -c '...'`: one password, once.
2. **In your home, no sudo.** PowerShell and `gh` from their vendors' release archives, into `~/.local/share` and
   linked into `~/.local/bin`. The version and the sha256 of each archive are pinned in the script (`pwsh_version`,
   `gh_version` and their `*_sha256_*`), so the tag's signature covers them; each download is checked with
   `sha256sum -c` before it is extracted, and the chain stops at the first failure. One line for each, then the one that
   puts `~/.local/bin` on this shell's PATH when it is not there. No `curl | sh` anywhere.
3. **The owner's gestures, in order**, each `[done]` or `[todo]` where the machine can tell:
   1. `sudo`: the root line.
   2. The GitHub login, a secret typed by you: `gh auth login` on your own PC; on a server or a container, a
      fine-grained token limited to the machine's repos, with an expiry, pasted into a line that shows nothing of it,
      asks again until it gets one, hands it to `gh auth login --with-token` and says which login is then in place
      (stage 2, « The GitHub token »).
   3. The installer: the machine named first (`BRAIN_MACHINE` in the file a login shell reads: `~/.bash_profile`
      when it exists, as on Fedora, else `~/.profile`; before its first ledger line; a host name that is not a plain
      name asks for `--machine`), the
      engine's clone when it is not there yet, its tag verified against your brain's `allowed_signers` (with
      `--personal`; as `start.sh` does it, only an SSH signature of that very tag counts, else the line says « NOT
      verified »), then the plan, read, then `-Apply` (it changes `~/.claude`).
   4. git's identity: one line, in bash, that asks for your name and your e-mail, and writes them on a `y`; Enter keeps what is set.
   5. The seat: `brain seat set @ACCOUNT --default`, an alias of yours in place of `@ACCOUNT`, then `--apply` in your own
      terminal (the engine is needed: it is always `[todo]` here, and `brain seat` says whether one is declared).
   6. Arming the alerts pass: a scheduler (the lingering or the crontab, in the root line), the notification topic,
      a key you add to that login file yourself, then the installer's `-Apply` again, which installs the schedule.
      It is `[done]` only with both the topic and a scheduler.

It never prints a secret: a token, a topic or git's email are said set or not, never shown. The printed commands
carry no trailing comment and no `<placeholder>` (a pasted `<x>` is a redirection, a `#` in zsh an argument). Each is one
line that works as it is printed, or refuses: what to replace is in capitals and is no value its reader takes
(`@ACCOUNT` is no alias; `start.sh` refuses `OWNER/REPO`, and a clone of it fails), and what git would take for a value is asked for.

## Stage 2: `brain launch`

(`wi-brain-launch-recipe`; the code is `brain/launch.py`, its tests `tests/test_launch.py`.)

Once the engine is installed, `brain launch` settles the machine it runs on: it reads what the machine should be (its
recipe), then the machine itself, and says step by step what is done, what is left and who does it.

```bash
brain launch                 # the plan: reads, changes nothing
brain launch --apply         # yours, in your own terminal: does the brain's steps, then reads everything again
brain launch --json          # the same as a lifecycle.report/v1 document
```

```text
machine  box1: engine 0.13.0, personal brain /srv/code/brain
quota    week 41 % (resets 2026-12-24 22:00 UTC)

Yours, in order (each typed by you, on this machine)
  done     recipe: config.json hosts.box1: projects the registry's own, lab; harnesses claude-code; schedules on; GitHub token; installs lab-timer
  done     tools: stage 0: nothing required is missing
  todo     linger: lingering off for ada: the timers would stop with your last session
           sudo loginctl enable-linger ada
  todo     github: the login here reaches the whole account: a fine-grained token you create at ...
           (unset GH_TOKEN GITHUB_TOKEN; export GH_HOST=github.com; trap "stty echo" EXIT; trap "" TSTP; stty -echo; while :; do printf "GitHub token, github_pat_... (nothing shows): "; read -rs T || exit; echo; case $T in github_pat_*) break;; esac; done; printf %s "$T" | gh auth login --with-token && gh auth setup-git || echo "not done: see above"; case $(gh api -i user) in *X-Oauth-Scopes*) echo "login: the WHOLE account";; HTTP/?.?" 200"*) echo "login: a fine-grained token";; *) echo "login: not known";; esac)
  ...
  todo     git: git has no user.name nor user.email here (your name on the commits): the line below, in bash, asks for them
           (printf "Your name on the commits (Enter keeps the one set): "; read -r N; printf "Your e-mail on them (the same): "; read -r E; printf "Write [%s] [%s]? y, then Enter: " "$N" "$E"; read -r Y; if [ "$Y" = y ]; then [ -z "$N" ] || git config --global user.name "$N"; [ -z "$E" ] || git config --global user.email "$E"; fi; echo; git config --global user.name && git config --global user.email || echo "not done: git needs both")
  todo     seat:claude-code: no seat for claude-code: the account it works on, by an alias of yours in place of @ACCOUNT, the @ included (never an e-mail address; as printed, it is refused)
           brain seat set @ACCOUNT --default
           brain seat set @ACCOUNT --default --apply
  ...
The brain's (brain launch --apply)
  todo     clones: to clone into /srv/code: lab, engine; the pre-push hook to write in brain
           brain projects clone
           brain prepush install --repo /srv/code/brain
           brain prepush install --repo /srv/code/brain --apply
  todo     schedules: create alerts-pass
  waits    install:lab-timer: lab's checkout is not here yet (the hourly reading)

Checked
  done     rules: a session starts with the rules (7217 characters)
  done     doctor: brain doctor: no error

left     to do: 4 of yours, 3 of the brain's, 0 check(s); nothing was changed
next     your gestures above, then brain launch --apply in your own terminal
```

### The recipe: `hosts.<machine>` in `config.json`

The machine's name is the one `brain doctor` prints (`$BRAIN_MACHINE`, else the host name). Every key is optional; a
machine with no entry gets the smallest recipe (the registry's own project, Claude Code, every schedule).

```json
"hosts": {
  "box1": {
    "repos_root": "~/code",
    "projects": ["lab"],
    "harnesses": ["claude-code"],
    "schedules": true,
    "github": "token",
    "profile": {"base": "default"},
    "item": "wi-box1-launch",
    "install": [
      {"name": "lab-timer", "project": "lab", "about": "the hourly reading",
       "argv": ["python3", "tools/timer.py"], "apply": ["--apply"], "expect": "^nothing to do$"}
    ]
  }
}
```

| Key | What it says | Read by |
|---|---|---|
| `repos_root` | the folder that keeps the registry's checkouts ([partial-machine.md](partial-machine.md)) | `brain projects clone`, `brain launch` |
| `projects` | the registry's projects this machine holds, beside the registry's own (always held) | the same: `brain projects clone` then plans these alone (`--project P` still names any); undeclared, it plans the whole registry, and `brain launch` the registry's own |
| `harnesses` | the agent harnesses that work here, each with a seat; default `claude-code`, the one whose plugin and rules are checked | `brain launch` |
| `schedules` | whether the registry's `schedules:` run here; default `true`. `false`: none, and the next install removes those it installed | `brain schedule`, `brain launch` |
| `github` | `login` (your own PC) or `token` (a fine-grained token limited to the machine's repos, with an expiry: a server, a container). The kind, never a credential. Undeclared: `login` on Windows, `token` on Linux (on a Linux PC of your own, say `login`); on macOS any working login passes, its kind said | `brain launch` |
| `profile` | `{base, components}`, the profile this machine runs in place of `tier`; its own `profile.json` (`brain profile set`) still wins until `brain launch --apply` writes the recipe's | `brain profile`, the installer, `brain launch` |
| `item` | the work item of this machine's launch: `brain launch` prints the `brain item set` line that records on it what is left | `brain launch` |
| `install` | the projects' own install commands this machine needs (below) | `brain launch` |

The entry is closed: `brain check` and `brain config --check` refuse a key or a value the schema does not know, a
project the registry does not load, and an install command of a project the machine does not hold. **An engine older
than a key refuses it in CI** (a note elsewhere): write one only once every machine, and your brain's CI, run an
engine that knows it. The name is matched exactly, by every command, and a recipe under a name no machine has (a
capital, a dot) is an error. A value of the wrong type is an error for each command that reads it (exit 2), never a
guess.

### A project's own install command

A project may need something of its own on the machine, a timer say. The brain does not know what: the recipe names
the project's command and how to tell it is done.

- `argv` is its **plan**: the program and its arguments, run in the project's root, never through a shell. It must
  change nothing. It is printed, so it holds no secret.
- `expect` is a regular expression, read line by line (`^` and `$` are a line's), that the plan's output matches once
  nothing is left, with exit code 0.
- `apply` is what is added to `argv` to do it, by default `--apply`.

`brain launch` runs the plan and says `done` or `todo`; `--apply` runs `argv` with `apply`, then the plan again: a
command that ends well and is still to do is a failure. It comes after the clones, and on Linux it waits for the
lingering session (a user timer stops with your last session until then). What the command prints is never shown nor
kept, since it may name a secret: on a failure the step says the exit code and the lines that say why. An `argv` that
already holds the `apply` arguments is refused. From an agent's session it is not run at
all, not even its plan (`unknown`): the owner guard cannot see what a declared command does.

### The steps

| Step | Whose | Done when |
|---|---|---|
| `recipe` | yours, a pull request | `config.json` names the machine; a doubt on its identity (`brain doctor`) stops the apply |
| `tools` | yours | stage 0, run again from the engine's clone when there is one, misses nothing |
| `linger` | yours, `sudo` | `loginctl` says lingering is on (or systemd's own file) and your user manager answers: it does not in a shell entered by `su` or `sudo -iu`, where the timers wait; a crontab needs none; nothing to do when nothing is scheduled here, on Windows and on macOS |
| `github` | yours, a secret | GitHub answers the login `gh` holds, git uses it, and it is the kind due here; where a token is due, it has an expiry and reads this machine's private repos and no other |
| `claude` | yours, an account | `claude auth status` says it is logged in; nothing to do on a machine where the desktop app brings its own copy and login |
| `engine` | yours | the engine is not behind the brain's pin |
| `hooks` | yours, the installer's `-Apply` | Claude Code holds the core plugin with its hooks |
| `git` | yours | `user.name` and `user.email` are set |
| `seat:<harness>` | yours, an account | `brain seat` declares one for the harness, and, when the default seat keeps its Claude account (`--login`), the account in use here is one a seat keeps: this session's, else the `claude` CLI's login; the line says when it is another seat's than the default |
| `topic` | yours, a key | a login shell, which is what a timer starts, finds the notification channel's variables set |
| `profile`, `clones`, `schedules`, `install:<name>` | the brain's, `--apply` | the machine is as the recipe says; each checkout has the pre-push hook (below) |
| `rules` | checked | the installed plugin's own SessionStart hook, run as Claude Code runs it, gives the brain's rules |
| `doctor` | checked | `brain doctor` has no error |

A step is `done`, `skipped` (nothing of the kind here), `todo`, `waits` (after another one still to do), `unknown` (a
tool slow, down or answering something else: never taken for done) or `failed`.

- **Nothing is remembered.** Each run reads the machine, so a run cut between two steps is resumed by the next one,
  and on a settled machine a second run changes nothing.
- **The last lines.** `left     to do:` counts what is still to do or waits. A step that failed is not in these numbers: it
  is named after them (`1 failed: clones`), and so is one that did not answer (`not read: linger`).
- **The clones' hooks.** A clone made by `--apply` gets the pre-push hook at once, by the writer of `brain prepush install`:
  no push to `main`, whatever the harness. A checkout of the recipe that has none, made by hand or by a run cut in the
  middle, is `todo`: `brain launch --apply` writes it, or that command with its own `--apply`, even while the clones wait
  for the GitHub login. A pre-push hook of another tool is left as it is, and said; so is a hook that is a link to
  anything but the brain's hook as it is: a write would change the file it points to. The step says where the link leads
  when that is missing, or a hook of the brain's. In the checkout's own git folder, a link that leads nowhere is `todo`
  and yours: git runs no hook there. The step prints a line that takes out each one, then the one that writes the
  brain's. In another hooks folder it is said alone.
  - It is written in the checkout's own git folder alone. Where `core.hooksPath` names another folder (one that all your
    repos share, one in the work tree), and for a linked worktree, nothing is written: the step names the file, says
    whether an older hook of the brain's is there, and it is yours to write. Where it names no folder (`/dev/null`), the
    hooks are switched off: the step says so. Hooks that do not read are said and left.
  - Your brain's own installer (`config.json` `engine.installer`) may write more in the checkouts it finds: a
    `post-checkout` hook, say, with the settings it copies. It ran before the engine's clone was there. When the
    registry's checkout has such a hook (its first comment is in the installer's text) and the engine's clone beside it has none, the step is yours: the installer's
    plan, then its `-Apply`.
- **The GitHub token.** You paste it into the line the step prints, in bash: `read -rs` shows nothing as you do, the pipe
  gives it to `gh auth login --with-token`, and `gh` keeps it (on Windows, `gh auth login` asks for it, masked).
  Make it for the repos the step names, with Contents, Pull requests and Commit statuses read and write.
  - Commit statuses is for `brain review stamp --pr`, which posts the review on the pull request's head: without it GitHub
    refuses, and the command ends with 1. A token made before does not say what it lacks, and `brain launch` cannot tell:
    add the permission on the token's GitHub page, which needs no new paste.
  - An empty paste, or one that does not start with `github_pat_`, is asked again: given an empty token, `gh` opens its
    browser login, which reaches every repo of your account. If a code or a browser page appears, stop there: it is
    that login.
  - Paste it once: a second line pasted after it goes to your shell, which shows it.
  - `not done: see above` means that `gh` did not keep the token, or that git does not use it yet: its own words, just
    above, say why.
  - The last words are the login in place, read from GitHub's answer: `a fine-grained token` (`brain launch` says what
    it reads), `the WHOLE account` (a login of before, say) or `not known`.
- **A login wider than the machine.** A token is due where the recipe says `github: token`, and on a Linux machine whose
  recipe says nothing. There the step stays `todo` for an account's login, a token with no expiry, a token that reads a
  private repo which is not this machine's, and one that does not read a private repo which is.
  - The machine's repos are the registry's own and those of its recipe's `projects`, by each checkout's own remote. The
    step says how many others the token reads, never which. It names the machine's own that the token does not read:
    a clone or a pull of these would fail later. GitHub answers the same for a repo that does not exist. A checkout
    that is here with no remote is not asked for.
  - A fine-grained token covers one owner's repos, its « resource owner ». The step says which of the machine's cannot be
    in its list. For a token made for another owner than the machine's, it says which owner to make the next one for: the
    registry's, unless that repo is public.
  - Either correct the token's list on its GitHub page, which needs no new paste, or declare the project the machine does
    hold.
  - A checkout whose remote still has a repo's old name is found by its new one.
  - A login in `GH_TOKEN` or `GITHUB_TOKEN` is read too, since `gh` and git take it first. Pasting a token does not
    change it: the step then asks you to take the variable out.
  - Public repos are not counted, not even one the token may write: any login reads them.
  - The step is `unknown` when GitHub does not say what the token reads, and when the repos in question may be the
    machine's: one GitHub did not answer for (renamed there, maybe), or a checkout whose remote names no repo on
    github.com (an ssh alias, another host), may be any of them. For the second,
    `git remote set-url origin URL`, with its URL on github.com, settles it.
  - The login git uses clones as soon as it works, whatever is left to do about it.
- **What it reads of the login.** `brain launch` does not read, store or print the token `gh` holds. It asks GitHub
  through `gh` (`gh api -i rate_limit`) and reads two headers of the answer: an account's login has scopes, a
  fine-grained token none; a token with an expiry says its date, and the plan says so 14 days before. An answer with
  neither may be the one GitHub gives to anybody: `gh` asks without a login when it cannot read the one it holds (a
  keyring locked, or out of this session's reach). `gh api user` then tells, by its status alone: refused (401), the step
  is `todo` and the clones wait. Where a token is
  due, it also asks for the list of the private repos the token reads (`gh api user/repos`), then, one by one, for the
  machine's own repos that this list lacks (`gh api repos/OWNER/REPO`): a public one answers, a private one does not.
- **The Claude login.** `claude auth login` is Claude Code's own, in your browser: the step reads from `claude auth
  status` whether it is logged in and until when, never the account, and says the days left once they are under 14.
  Where Claude Code never ran, the plan does not start it. The login belongs to your account, not to the machine;
  `seat` says which account that is, by an alias.
- **A credential in the registry's `origin` URL** (a user and a token before the host) is another matter: `brain projects clone`
  builds each clone's URL from that one and keeps it, so it is on git's command line while a clone runs and in each new
  checkout's `.git/config`. What is printed and reported leaves it out. Take it out of the `origin` first
  (`git remote set-url origin https://github.com/OWNER/REPO.git`): git then uses the login `gh` holds.
- **Tasks left in the crontab.** A run in a shell without your systemd manager (`su`, `sudo -iu`) may have put the
  schedules in your crontab. Once the manager answers, the `schedules` step is yours: it prints the line that takes
  them out and keeps every other one (your crontab as it was stays in `~/crontab.before`, and a step that fails leaves
  the crontab alone), then the apply installs the timers.
- **The quota** line shows the state of the account's windows as this machine last read it: a machine is not launched to
  relieve an account at its own limit.
- **What is left** after an apply is kept in `<BRAIN_HOME>/launch/report.json`, and `brain queue`, on that machine, lists
  your gestures (`launch-<step>`) until an apply finds them done. With `item` in the recipe, the plan also prints the
  `brain item set` line that records them where every machine reads them, for a pull request of your brain.
- **Exit codes**: 0 done or nothing to do (gestures may be left: the report's `partial`), 1 when a step failed, 2 when
  refused, nothing changed: a recipe that does not read, no personal brain, or `--apply` from an agent's session or on a
  machine whose identity is in doubt.

The report is a `lifecycle.report/v1` document ([lifecycle.md](lifecycle.md)): the brick `machine`, its verb `install`,
`from` and `to` the engine, `desired` the pin. Each step carries three keys more, `state`, `who` (`owner`, `brain`,
`check`) and `commands`, and the document one, `item`: a reader of the format ignores them.

`brain launch` runs no `sudo`, opens no connection to another machine and starts no service that the recipe, or the
registry's `schedules:`, does not name. What it does not settle yet: a local telemetry collector on a machine without
a container runtime, the machine's roles and which machine owns a job.

## Moving a pin

A new PowerShell or `gh` is a PR that changes the version and the sha256 of each archive the script names, read from
the vendor's own release (PowerShell's `hashes.sha256`, in UTF-16; `gh`'s `gh_<version>_checksums.txt`). The CI's
`preflight` job then downloads them and checks them on Ubuntu.

## Tests

- `tests/test_preflight.py`, under `dash` with a PATH of stubs (a tool is missing by being left out; each stub logs its
  call): the root line per distribution, the home installs per architecture, the gestures' order and states, the exit
  codes, the escaping of a value written into a printed command (quotes, `$`, `%`, a newline), and that no tool that
  changes a machine is ever called (nor `pwsh`, nor `gh`) and no file is written. Skipped on Windows, apart from the
  checks of the file.
- `tests/preflight_containers.sh`, the CI's `preflight` job: the script in bare Ubuntu 24.04 and Fedora 41 (images
  pinned by digest), then on Ubuntu its root line run as root, its home installs as a plain user, the preflight again
  (`ready`, exit 0, and the list of the home's files the same before and after it, with the real `pwsh` and `gh` in
  place) and the installer's plan under the home `pwsh`.
- `tests/test_start.py`: `start.sh` beside a chosen preflight, with stubs of `gh`, `curl` and `sudo` and a real git: the
  plan writes nothing, a server's token is said before the browser login, each failure stops what follows (either of the
  real preflight's two installs too), a second run repeats nothing, a tag signed by another key, by a key of the machine's keyring or under another tag's name is
  refused. The browser login itself is not tested.
- `shellcheck --shell=sh` on the three scripts.

Measured on 2026-12-09 in a bare Ubuntu 24.04 container: one root line (`git python3 python3-venv libicu-dev curl
cron`), then PowerShell 7.6.11 and `gh` 2.106.1 in a plain user's home with no sudo, then `ready` with nothing written
into the home, and the installer's plan ran under that `pwsh`. The same on Alpine 3.20 (`bash git python3 icu-libs`,
the musl archive).

## Limits

- Linux first. On macOS it checks, and names Homebrew's line; there is no home archive there, and it says that
  `brain schedule` has no macOS scheduler yet.
- The preflight's output is for a person. If a program reads it one day, it gets a versioned document
  (`lifecycle.report/v1`, as stage 2's), not this text.
- The preflight does not know the machine's recipe (its repos, its harnesses): stage 2 does.
- Stage 2 was tested with the expiry header GitHub documents for a fine-grained token, not yet with a real one. On
  Windows and macOS there is no lingering session: the tasks run while you are logged on.
