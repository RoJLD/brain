# Launching a machine: stage 0, the preflight

(`wi-brain-launch-preflight`; the script is `installer/preflight.sh`, its tests `tests/test_preflight.py` and
`tests/preflight_containers.sh`.)

Launching a workspace on a machine (a server, an SSH host, a container to work in) goes in three stages. Stage 1 is
the installer (`installer/install.ps1`: a plan, then `-Apply`), which exists; stage 2, declaring the machine and its
seat and cloning what its role needs, is to come. Stage 0 comes first because it cannot rely on the engine it
prepares: a POSIX script that needs nothing but a shell. It says what the machine lacks with the command for each,
prints the owner's gestures in the order they are done, and **changes nothing**: it never runs `sudo`, never
downloads, never writes a file. Run it on the machine it checks, as the user who will work there.

## Get it and run it

With git, from a clone of the engine at its tag (verify the tag first when you hold your brain's `allowed_signers`:
[identity.md](identity.md), « Signed releases »):

```sh
git clone --branch vX.Y.Z https://github.com/RoJLD/brain.git ~/brain-engine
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
| `python3` 3.10 or later, with `venv` and `ensurepip` | yes: the command's venv | the root line (`python3-venv` on Debian and Ubuntu); an older Python is said, not patched |
| `pwsh` | yes: the installer's language | PowerShell in your home, no sudo (x86_64, arm64; musl on Alpine) |
| ICU (`libicuuc`) | yes, for `pwsh`: it does not start without it | the root line (`libicu-dev` on Debian and Ubuntu, `libicu` on Fedora and openSUSE, `icu-libs` on Alpine, `icu` on Arch) |
| `gh` | no: the GitHub login and the PRs | `gh` in your home, no sudo |
| `curl` (or `wget`), `tar` | for the home installs | the root line |
| `claude` | no: the installer's Claude Code steps | found on the PATH, in `~/.local/bin`, or where the desktop app's remote mode puts its CLI (`~/.claude/remote/ccd-cli/<version>` or `<version>-<build id>`: the newest runnable one, then passed to the installer as `-Claude`, which wins over a `config.json` `hosts.<name>.tools.claude` entry: drop it from the command to let the entry choose) |
| the scheduler | for the alerts pass | lingering off joins the root line (`loginctl enable-linger`; read from systemd's own file when the user has no logind session, after `su -`); without a user systemd, the crontab (`cron`, `cronie`) |
| `~/.local/bin` on the PATH | where the command and the home installs land | said; most distributions' `~/.profile` adds it at the next login once it exists |

The package names follow the package manager it finds: `apt-get`, `dnf` or `yum`, `zypper`, `apk`, `pacman`; with
none of them it lists the packages in a sentence, not a command. As root the line runs as is; otherwise through
`sudo`, else `su -c`.

It starts none of the tools it looks at but `git` (`--version`, `config --global`) and `python3` (isolated, `-I`, from
`/`: no module of the current folder runs). `pwsh` and `gh` are never started, because both write into the home at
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
   `sha256sum -c` before it is extracted, and the chain stops at the first failure. No `curl | sh` anywhere.
3. **The owner's gestures, in order**, each `[done]` or `[todo]` where the machine can tell:
   1. `sudo`: the root line.
   2. The GitHub login, a secret typed by you: `gh auth login` on your own PC; on a server or a container, a
      fine-grained token limited to the machine's repos, with an expiry, then `gh auth login --with-token`.
   3. The installer: the machine named first (`BRAIN_MACHINE` in the file a login shell reads: `~/.bash_profile`
      when it exists, as on Fedora, else `~/.profile`; before its first ledger line; a host name that is not a plain
      name asks for `--machine`), the
      engine's clone when it is not there yet, its tag verified against your brain's `allowed_signers` (with
      `--personal`), then the plan, read, then `-Apply` (it changes `~/.claude`).
   4. git's identity, with the two `git config --global` lines.
   5. The seat: `brain seat set ACCOUNT --default`, then `--apply` in your own terminal (the engine is needed: it
      is always `[todo]` here, and `brain seat` says whether one is declared).
   6. Arming the alerts pass: a scheduler (the lingering or the crontab, in the root line), the notification topic,
      a key you add to that login file yourself, then the installer's `-Apply` again, which installs the schedule.
      It is `[done]` only with both the topic and a scheduler.

It never prints a secret: a token, a topic or git's email are said set or not, never shown. The printed commands
carry no trailing comment and no `<placeholder>` (a pasted `<x>` is a redirection, a `#` in zsh an argument): what to
replace is in capitals (`ACCOUNT`, `OWNER/REPO`).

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
- `shellcheck --shell=sh` on both scripts.

Measured on 2026-12-09 in a bare Ubuntu 24.04 container: one root line (`git python3 python3-venv libicu-dev curl
cron`), then PowerShell 7.6.11 and `gh` 2.106.1 in a plain user's home with no sudo, then `ready` with nothing written
into the home, and the installer's plan ran under that `pwsh`. The same on Alpine 3.20 (`bash git python3 icu-libs`,
the musl archive).

## Limits

- Linux first. On macOS it checks, and names Homebrew's line; there is no home archive there, and it says that
  `brain schedule` has no macOS scheduler yet.
- The output is for a person. If a program reads it one day, it gets a versioned document (`launch.report/v1`,
  additive only), not this text.
- It does not know the machine's recipe (its role, its repos, its harnesses): that is stage 2's, with the clone plan.
