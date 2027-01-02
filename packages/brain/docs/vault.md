# Runbook: data classes and the vault

What a brain may send where, and how what leaves a machine is protected. Two commands:

- `brain classes`: every store of the brain declares a **data class** in `config.json` (`classes.stores`), and the
  class says where the store may go and how. `brain check --all` refuses a tracked file without a class and a
  destination its class forbids; an engine store the brain leaves undeclared takes its suggested class, and is noted.
- `brain vault`: what leaves a machine is **sealed client-side to public keys** (age, gpg as the fallback): a device
  key per machine and an offline recovery key, two recipients at least for every sealed store. Sealing needs no
  secret, so it runs unattended; opening is a human act in the owner's own terminal. A daily canary per recipient
  proves the keys still open what is sealed, and `brain health vault` turns red when it stops.

Three rules hold everywhere:

- no private key in the repo, a hook, a scheduled task's command line or a log: only public recipients enter
  `config.json`; `brain vault recipient add` and `brain check --all` refuse anything private;
- `brain vault open`, `drill`, `reseal --apply` and `device init` refuse to run in an agent session (`CLAUDECODE`,
  `CLAUDE_CODE_ENTRYPOINT` or `BRAIN_AGENT_SESSION` set): a session may seal, run the canary and read the health,
  never decrypt or create a key; the guard refuses them to a session's tool call before they run, and every other
  program that decrypts (`age -d`, `gpg -d`, `sops -d`, the OS keystores' readers: docs/guards.md « No agent
  decrypts », threat T05);
- sealing is not scanning: whoever builds an archive scans it for secrets and leaves out the `resident` class first.

## Data classes

| Class | Where it may go |
|---|---|
| `public` | anywhere, once `brain check --public` passes |
| `private` | the private repo in clear; off the machine otherwise only sealed |
| `confidential` | never in clear in git or with a third party; sealed off the machine |
| `sealed` | never in git; off the machine only sealed client-side |
| `resident` | never leaves the machine, even sealed (a residency clause) |
| `secret` | never in the brain: key values live in a keystore or a password manager |
| `tenant:<id>` | a hosted team's store: its own private repo, sealed to its own recipients only |

`brain classes --matrix` prints how each class may take each exit (`git-public`, `git-private`, `offsite`, `backup`,
`devices`, `third-party`, `cloud-model`, `local-model`): `clear`, `sealed`, `opt-in` (only when the store names the
exit in its `to`) or `never`.

```
brain classes                 every store: its class, tracked files, machine paths, exits; the engine stores at their
                              default class; the sources read through a closed list of keys; notes, waivers, errors
brain classes --check         exit 1 on a store without a class or a destination its class forbids (brain check --all too)
brain classes PATH...         the store and class of each path (a repo path, $BRAIN_HOME/..., ~/...)
brain classes --suggest       a starting classes block for config.json, to edit; a brain that declares classes gets
                              only the engine stores it misses
```

The check reads reality:

- every tracked file has a class: the first store whose glob matches it, in the file's order (specific stores first,
  a catch-all `**` last);
- every store the engine writes outside the repo has a class (below): one the brain does not declare takes its
  suggested class, and the check notes it without failing until it is declared; a name at the top of `$BRAIN_HOME`
  that no store covers (a newer engine's store, one made by hand) is noted the same way, `sealed` by default;
- tracked files whose class does not allow the repo's remote in clear are refused (`git-private`, or `git-public` when
  the remote is one of `public.repos`); a tracked `*.age` or `*.gpg` file is sealed, and an empty `.gitkeep` holds no
  data;
- an exit in `to` that the class says `never` for is refused;
- a class is at least the strictest `classes: {floor: ...}` along its project's scope chain (`scopes.yaml`, read when
  it exists).

A known gap is written as a waiver, `waive: {exit: reason}` on a store (a reason of 15 characters or more): it is
printed by every check instead of failing. `brain init` writes a starting block; `brain classes --suggest` prints one.

### The engine's own stores

Every name the engine writes under `$BRAIN_HOME` is one of its stores (`brain.classes.ENGINE_STORES`), with a
suggested data class and a format class, which says how it is read and written (`truth-local`: what nothing else
keeps, backed up before a write-back; `log`: append-only; `derived`: rebuilt, never migrated; `install`: rebuilt by
the installer; `external`: another tool's, read only; see [formats.md](formats.md)). A test of the engine fails on a
name its code writes there that the list does not hold, so a new store comes with its class in the same change.

| Store | Path | Class | Format | Holds |
|---|---|---|---|---|
| `ledger` | `$BRAIN_HOME/ledger` | sealed | log | the token ledger's events, the session records' lines, the engine's timings and errors |
| `sessions` | `$BRAIN_HOME/sessions` | sealed | truth-local | the session records, the children's reports |
| `resume` | `$BRAIN_HOME/resume` | sealed | derived | the resume packs |
| `digest` | `$BRAIN_HOME/digest` | sealed | derived | the digests |
| `vault` | `$BRAIN_HOME/vault` | sealed | truth-local | the sealed copies, the canaries, the device's public facts, the apps' machine secrets (sealed) and their openings' log |
| `transcripts` | `~/.claude/projects` | sealed | external | the agent's transcripts |
| `usage` | `$BRAIN_HOME/usage` | sealed | log | the token ledger's views, `quota.json`, the session starts, the audits |
| `budget` | `$BRAIN_HOME/budget` | sealed | truth-local | the context budget watch's marks |
| `night` | `$BRAIN_HOME/night` | sealed | truth-local | the night queue (`queue.json`), each night's runs (the lots' result files and hand-over notes) and its digests ([night.md](night.md)) |
| `session-rules` | `$BRAIN_HOME/session-rules` | sealed | truth-local | the rules injection's marks per session (inject-rules.sh writes `<session>.ok`, budget.sh `<session>.seen`) |
| `forecast` | `$BRAIN_HOME/forecast` | sealed | derived | the forecasts |
| `adapters` | `$BRAIN_HOME/adapters` | sealed | derived | the graph adapters' state, one folder per adapter: a target's id table, rebuilt when lost ([tiers.md](tiers.md#graph-adapters)) |
| `announce` | `$BRAIN_HOME/announce` | sealed | truth-local | the decisions already announced to a session |
| `handover` | `$BRAIN_HOME/handover` | sealed | truth-local | the hand-over notes and their mirror, who took which (`successions.json`), the cockpit's launch scripts |
| `owner` | `$BRAIN_HOME/owner` | sealed | truth-local | this machine's switch of the push-back (`pushback.json`, [owner.md](owner.md#the-push-back)) |
| `inbox` | `$BRAIN_HOME/inbox` | sealed | log | the owner's messages to sessions |
| `features` | `$BRAIN_HOME/features` | sealed | derived | the feature stores' indexes |
| `notes-index` | `$BRAIN_HOME/notes-index` | sealed | derived | the notes home's search index, one per home (`brain notes find`) |
| `cache` | `$BRAIN_HOME/cache` | sealed | derived | the app metadata's picked keys, the governor's and the guards' caches, the release forecast per engine checkout, what the cockpit last probed (`cockpit-probes.json`: every project's alerts, audit findings and digest text, the confidential ones' included; readable by you alone), each project's last audit counts (`audit/`) |
| `memory-sync` | `$BRAIN_HOME/memory-sync` | sealed | truth-local | the memory export's state, alerts and backups |
| `schedules` | `$BRAIN_HOME/schedules` | sealed | truth-local | the scheduled tasks this machine installed |
| `alerts` | `$BRAIN_HOME/alerts` | sealed | truth-local | the alerts already raised |
| `machine.json` | `$BRAIN_HOME/machine.json` | sealed | truth-local | this machine's first sight: name, OS install anchor (a sha256), local id; its seats, each with a sha256 of its Claude account's id when it keeps one |
| `facts.json` | `$BRAIN_HOME/facts.json` | sealed | derived | the machine's last facts with their source |
| `content` | `$BRAIN_HOME/content` | sealed | derived | the snapshot of the brain's rules at main's commit, and the compiled content's work folders (brain.compiled) |
| `compiled` | `$BRAIN_HOME/compiled` | sealed | derived | the compiled content the session start injects, each level within its budget |
| `heartbeat.json` | `$BRAIN_HOME/heartbeat.json` | sealed | derived | this machine's heartbeat, in counts only (brain status --machines) |
| `locks` | `$BRAIN_HOME/locks` | sealed | derived | the single-instance locks (the cockpit, the alerts pass) and their holder's pid; the merge queue's lease locks, `ship.lock` and `ship-queue.lock` (brain.filelock: holder, TTL, stale break; never on a network share) |
| `probes` | `$BRAIN_HOME/probes` | sealed | derived | the dependency probes' last run |
| `notify` | `$BRAIN_HOME/notify` | sealed | truth-local | the notifications' state, the quiet hours |
| `secrets` | `$BRAIN_HOME/secrets` | **secret** | truth-local | the stack bundles' secret files |
| `ipc` | `$BRAIN_HOME/ipc` | **secret** | truth-local | the machine's token for the Brain's local services (`brain ipc token`) |
| `collector` | `$BRAIN_HOME/stacks/sovereign/data/otel-collector` | sealed | log | the telemetry collector's data |
| `stacks` | `$BRAIN_HOME/stacks` | sealed | truth-local | the rendered stack bundles and their data |
| `telemetry` | `$BRAIN_HOME/telemetry` | sealed | truth-local | the telemetry consent record and the report outbox |
| `code-index` | `$BRAIN_HOME/code-index` | sealed | derived | the code index's bundles; codebase-memory-mcp's binary, store and record (`cbm/`) |
| `code-index-record` | `$BRAIN_HOME/code-index.json` | sealed | truth-local | the repos indexed |
| `code-map` | `$BRAIN_HOME/code-map` | sealed | derived | the code maps |
| `atlas` | `$BRAIN_HOME/atlas` | sealed | truth-local | the read projects' graph and lens registries, pinned at a commit (`brain graphs pin`) |
| `inventory` | `$BRAIN_HOME/inventory` | sealed | truth-local | the machines the read projects declare, by the closed list of fields, pinned at a commit (`brain machines pin`) |
| `views` | `$BRAIN_HOME/views` | sealed | derived | the renderings as of a point, never in a repo (`brain reference --asof`: `reference/<project>/<point>/`) |
| `public-check` | `$BRAIN_HOME/public-check` | sealed | derived | the public check's stamps |
| `launch` | `$BRAIN_HOME/launch` | sealed | derived | the last `brain launch --apply`'s report (`report.json`), whose gestures left `brain queue` lists |
| `reviews` | `$BRAIN_HOME/reviews` | sealed | truth-local | the reviews' findings and stamps |
| `ship` | `$BRAIN_HOME/ship` | sealed | truth-local | the local merge queue: the PRs queued per repo, their state and reason (`brain ship`, `queue.json`) |
| `claims` | `$BRAIN_HOME/claims` | sealed | truth-local | the claims this machine took and has not released, for the Stop hook's renewal (`brain claim`, `held.json`; the remote's `refs/claims` hold the truth) |
| `stream` | `$BRAIN_HOME/stream` | sealed | truth-local | the seat stream's private bare repo (this machine's branch `machines/<machine>` and the mirror of the others'), its state, the message key's public facts and the inbox's headers for the SessionStart hook (`brain stream`, `brain msg`; the bodies are sealed in it) |
| `merge-ready` | `$BRAIN_HOME/merge-ready` | sealed | derived | the merge gate's stamps, per repo and head (`brain merge-ready`) |
| `release` | `$BRAIN_HOME/release` | sealed | derived | this machine's last `brain release verify` (`verified.json`) and its checks' logs |
| `formats` | `$BRAIN_HOME/formats` | sealed | derived | the projects' format checks' last pass or fail, keyed by the hashes of their command and files (`brain formats check`) |
| `backup` | `$BRAIN_HOME/backup` | sealed | truth-local | copies taken before a write-back: a work tree's settings files and a brain's `config.json` before `brain migrate --apply` (`<project>-<key>/<folder>`, the last 10 each) |
| `archive` | `$BRAIN_HOME/archive` | sealed | truth-local | the branch archives' bundles when `config.json` `branches.archive.mode` is `bundle` and names no store (`brain.branches`: `<owner>/<name>`, else the repo's name, then `<date>/<branch>.bundle` or `.sha`), kept until the owner's `brain branches prune --apply` past their retention |
| `migrate` | `$BRAIN_HOME/migrate` | sealed | log | the applied-steps log of `brain migrate --apply` (`applied.jsonl`: each step applied to a file, its versions and its backup) |
| `spool` | `$BRAIN_HOME/spool` | sealed | truth-local | the sealed copies waiting to leave the machine and their index (`brain spool push`) |
| `blob` | `$BRAIN_HOME/blob` | sealed | truth-local | the sealed copies of the big files kept out of git, and their index (`brain blob`) |
| `session-archive` | `$BRAIN_HOME/session-archive` | sealed | truth-local | the session archive's index by session record, and its staged copies while a run seals them (`brain session-archive`) |
| `cockpit` | `$BRAIN_HOME/tui.json` | sealed | truth-local | the cockpit's settings |
| `cockpit-views` | `$BRAIN_HOME/cockpit-views.yaml` | sealed | truth-local | the views saved from the cockpit, until the personal brain's own file holds them |
| `themes` | `$BRAIN_HOME/themes` | sealed | truth-local | the cockpit's colour themes the owner imported, one file each |
| `update-check` | `$BRAIN_HOME/update.json` | sealed | derived | the last engine tags read |
| `net` | `$BRAIN_HOME/net` | sealed | truth-local | the external services' circuit breakers (`brain.net`) |
| `watch` | `$BRAIN_HOME/watch` | sealed | truth-local | the technology watch's history, one sqlite file per project (`brain watch`) |
| `outbox` | `$BRAIN_HOME/outbox` | sealed | truth-local | the outbound calls that failed, waiting to be sent again (`brain.outbox`) |
| `personal` | `$BRAIN_HOME/personal.json` | sealed | truth-local | the pointer to the personal brain |
| `profile` | `$BRAIN_HOME/profile.json` | sealed | truth-local | the machine's frozen tier profile |
| `automation` | `$BRAIN_HOME/automation.json` | sealed | truth-local | the machine's automation levels, which may only lower config.json's (`brain.automation`, [automation.md](automation.md)) |
| `venv`, `venvs`, `bin`, `engine-clones` | `$BRAIN_HOME/venv`, `venvs`, `bin`, `engine` | sealed | install | the command's environment (once `brain update` ran blue-green: a link to the active slot of `venvs`, one venv per engine version), its launcher, the tags' clones |

An undeclared store's default is never looser than `sealed` (`secret` for the secrets): no store is ever without a
class. A store meant to be looser (the telemetry outbox, meant to be shared) is declared so by the owner. To declare
the missing ones, paste what `brain classes --suggest` prints into `classes.stores` (a name the brain already uses
for another store gets `home-`).

### The read gate: how the engine reads `$BRAIN_HOME`

A reader of a store under `$BRAIN_HOME` asks `brain.classes` first, so a secret store can never be reached, not even
by mistake, and a store its class keeps from an exit never feeds that exit:

- `classes.home_store(store, exit)` returns the store's path, or refuses (`classes.Refused`):
  - a store with no machine path;
  - a `secret` store (`secrets`, `ipc`, or one the brain declares secret), whatever the exit, the engine's own reads
    included;
  - with an exit (`local-model`, `offsite`, a dataset...), a store `decide` says `never` for, or `sealed` when the
    caller does not seal.

  No exit means the read stays in the engine, on this machine.
- `classes.home_files(exit)` is the only walk of `$BRAIN_HOME`. It yields each file of each store the gate lets that
  reader read, a store at a time, each top name classed by the deepest store that holds it. It never enters a secret
  store's folder (one nested in another included), never follows a link or a junction, and refuses an unknown exit.
  A name no store covers is `sealed` by default.
- The engine's own secret stores (`secrets`, `ipc`) stay refused whatever the brain declares: a store over all of
  `$BRAIN_HOME`, or a looser re-declaration, never opens them, and `brain classes --check` notes such a
  declaration. `home_store` also refuses a path that holds a store the reader may not enter.
- `classes.home_names()` lists the names at the top of `$BRAIN_HOME` and opens nothing under them. The uninstaller and
  the check of unknown names use it.

`tests/test_classes_home.py` fails on any other walk of `$BRAIN_HOME` in the engine's code:
- in Python, a `glob`, `rglob`, `iterdir` or `walk` of `brain_home()` or of a name bound to it in the same function,
  and `os.walk`, `os.scandir`, `os.listdir`, `glob.glob` or `shutil.copytree` of it;
- in a hook's shell script, a `find`, `ls`, `du`, `tar` or `cp -r` of `$BRAIN_HOME`.

Reading one store's folder (`brain_home() / "ledger"`) is that store's own reader, not a walk of the home. The scan
is a floor, not a proof. It does not follow:
- a home passed to another function as an argument;
- a wrapper that returns `brain_home()`;
- an annotated or walrus binding;
- a shell option written before the path.

The engine's own listings of the home go through `home_names(home)`.

### What the engine reads and never writes

Some data the engine reads belongs to another tool (`brain.classes.SOURCES`). It is never written, and a file of it
is read through a closed list of keys:

- **the desktop app's session metadata** (`$LOCALAPPDATA/Claude-Data/*/claude-code-sessions`, read by the session
  tree, the governor, `brain tidy` and the SessionStart capture): `sessionId`, `cliSessionId`, `title`, `createdAt`,
  `lastActivityAt`, `isArchived`, `completedTurns`, `model`, `effort`, `branch`, `lineageDetached`, `prs` (counted),
  `cwd`, `autoArchiveExempt`, `displayParentSessionId`, `sshConfig` (that it is there, never what it holds), and in `spawnedFrom` its `sessionId`, `taskId`, `name`, `sideSession` and `userFork`. The keys that hold texts
  (`lastTurnReport`, `pendingSystemReminder`, `promptAppendSnapshot`, `remoteMcpServersConfig`, `spawnSeed`, and an
  e-mail address in most files) are never read and never reach a store: a test of the engine holds every reader to
  the list and scans what they write;
- **the app's worktrees** (`git-worktrees.json`): each worktree's `path` and `leasedBy`;
- **the notes a family of sessions shares** (`side-session-notes`): read whole by `brain resume` and the briefs;
- **Claude Code's state file** (`~/.claude.json`, or `$CLAUDE_CONFIG_DIR`'s): `accountUuid` in `oauthAccount`, the
  account of the CLI's login, to compare its digest with the one a seat keeps (`brain.seat`). The id is never kept,
  printed nor logged, and the names, the address, the projects, the servers and the keys beside it are never looked at.

## The vault: the owner's steps, once per machine

Disk encryption comes first (BitLocker, FileVault, LUKS; `brain doctor` reports it): a sealed remote next to a disk
in clear is a false sense of safety.

1. **The tool.** age: `winget install FiloSottile.age` (Windows; open a new terminal afterwards), `brew install age`
   (macOS), `apt install age` (Debian, Ubuntu). Without it the vault falls back to gpg (Git for Windows ships one).
   `brain vault status` says which adapters it finds.
2. **This machine's device key**, in your own terminal, not in an agent session:
   ```
   brain vault device init
   ```
   The key goes straight into the OS keystore (Windows: Credential Manager, entry `brain-vault/device`, kept on this
   machine only; macOS: the login keychain; Linux: a desktop's Secret Service, else `systemd-creds` with a TPM2; a
   container: a file the owner mounts, `BRAIN_VAULT_IDENTITY_FILE`: [how it is chosen](#the-keystore-is-chosen-by-itself)).
   The command prints only the public `age1...` recipient and the line that declares
   it; `$BRAIN_HOME/vault/device.json` keeps the public facts.
3. **The recovery key**, created by you alone, offline if you can (no network, no sync, no terminal transcript):
   ```
   age-keygen
   ```
   `brain vault status` prints the command for your vault: `age-keygen -pq` when the device key is post-quantum,
   `age-keygen -pq=false` when it is classic and your age (1.4 or later) makes the other class by default.
   It prints a date, `# public key: age1...` and `AGE-SECRET-KEY-...`. Copy the `AGE-SECRET-KEY-...` line on paper,
   twice, kept in two places; note the `age1...` public key; then clear the screen and close the terminal. Never paste
   that line anywhere else, and never into an agent's chat.
4. **Declare both** (public keys only), then commit `config.json` to your private repo:
   ```
   brain vault recipient add <machine> --kind device --age age1... --host <machine> --write
   brain vault recipient add recovery --kind recovery --age age1... --write
   ```
   Without `--write` it prints the entry it would add. The keys of a vault are all classic or all post-quantum: one of
   the other class is refused ([below](#every-key-to-post-quantum-one-sitting)). A gpg key is declared with `--gpg FILE` (an armored public key,
   copied into `vault/keys/`). Declare the two together: with one recipient, `brain health vault` fails.
5. **The first canary**, then the health:
   ```
   brain vault canary
   brain health vault
   ```
6. **The daily canary**: a scheduled task, your decision. Without it `brain health vault` fails after 26 hours
   (`canary_hours`). It runs as you, in your session (the keystore opens the device key there), with no key on its
   command line.

   Windows (PowerShell, not as administrator):
   ```powershell
   Register-ScheduledTask -TaskPath '\Brain\' -TaskName 'vault-canary-daily' -Description 'brain vault canary' -Action (New-ScheduledTaskAction -Execute (Get-Command brain).Source -Argument 'vault canary') -Trigger (New-ScheduledTaskTrigger -Daily -At 07:30) -Settings (New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 10))
   ```
   Check it with `Get-ScheduledTaskInfo -TaskPath '\Brain\' -TaskName 'vault-canary-daily'`.

   **A machine that is off at the run's time.** `StartWhenAvailable` starts a missed run after the next boot, but not
   always: a missed day is a gap in the vault's proof, and `brain health vault` fails 26 hours after the last seal. A
   brain that declares its schedules (`brain schedule`, in its project's entry of `projects.yaml`) adds a logon
   trigger, both triggers running a command that seals only when the day's canary is not done:

   ```yaml
   brain:
     schedules:
       vault-canary-daily: {command: vault canary --due 07:30, at: '07:30', at_logon: true}
   ```

   `brain vault canary --due 07:30` seals when a recipient has no canary sealed to its current key since the latest
   07:30 (local time), its canary failed, it is within 2 hours of `canary_hours`, or this machine's key has not
   opened its own since 07:30; it then says why (`canary due: ...`). Otherwise it prints `canary not due` and exits 0.
   So the 07:30 run seals each day, a logon after a boot catches up the day's run the machine was off for, and a
   second logon the same day seals nothing. Named `vault-canary-daily`, the declared schedule replaces a task
   registered by hand under that name (`brain schedule install --apply` adopts it, then rewrites it). The alerts pass
   watches the task (`alerts: scheduler: ['\Brain\']`); `tasks: {vault-canary-daily: {missed: 1}}` under the
   project's `alerts:` makes one missed day a warning rather than a late note.

   macOS: a LaunchAgent, `~/Library/LaunchAgents/brain.vault-canary.plist`, with the absolute path `which brain`
   prints:
   ```xml
   <?xml version="1.0" encoding="UTF-8"?>
   <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
   <plist version="1.0"><dict>
     <key>Label</key><string>brain.vault-canary</string>
     <key>ProgramArguments</key><array><string>/path/to/brain</string><string>vault</string><string>canary</string></array>
     <key>StartCalendarInterval</key><dict><key>Hour</key><integer>7</integer><key>Minute</key><integer>30</integer></dict>
   </dict></plist>
   ```
   then `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/brain.vault-canary.plist`.

   Linux: a user timer, `~/.config/systemd/user/brain-vault-canary.service`:
   ```ini
   [Service]
   Type=oneshot
   ExecStart=%h/.brain/bin/brain vault canary
   ```
   and `~/.config/systemd/user/brain-vault-canary.timer`:
   ```ini
   [Timer]
   OnCalendar=*-*-* 07:30
   Persistent=true

   [Install]
   WantedBy=timers.target
   ```
   then `systemctl --user enable --now brain-vault-canary.timer`.

   Each other machine that runs the brain gets its own task once it has its device key.

## Every day: the canary and the health

`brain vault canary` seals a fresh random nonce to each recipient alone (`$BRAIN_HOME/vault/canary/<name>.age`), keeps
its digest in `state.json`, then opens the one this machine's device key can open and compares the digests.

| `brain health vault` says | Meaning | Exit |
|---|---|---|
| `vault OFF (config.json declares no vault ...)` | nothing is sealed yet | 0 |
| `vault OFF on this machine (neither age nor gpg found ...)` | a Lite machine: available, off | 0 |
| `vault OK (N recipient(s), device X (age, wincred), last sealed: ...)` | every canary sealed within 26 h, this machine's opened | 0 |
| `vault FAIL (...): canary X: never sealed / sealed N h ago / error` | the proof stopped: run the canary, read its error | 1 |
| `vault FAIL (...): the device key X is missing from the keystore` | the keystore lost it: see "A lost or exposed key" | 1 |
| `vault FAIL (...): the device key X does not open: ...` | it is there, but its keystore does not open it or is not here: see "A lost or exposed key" | 1 |
| `vault FAIL (...): 1 recipient(s): a sealed store needs 2 at least` | declare the recovery key | 1 |
| `vault warning: no device key on this machine` | step 2 not done here | 0 |
| `vault warning: recovery: never drilled` | the yearly drill is due | 0 |
| `vault FAIL (...): ...: age refuses to mix post-quantum and classic keys` | a key of the other class was declared: change the one it names, or move them all ([below](#every-key-to-post-quantum-one-sitting)) | 1 |
| `vault warning: age 1.4 makes post-quantum keys by default ...` | a classic vault: plan the move before the next new key | 0 |
| `vault warning: age 1.2 knows no post-quantum key ...` | a post-quantum vault: install age 1.3 or later here | 0 |

`brain vault status` shows the adapters, the keystore and why it is that one, this machine's device, every recipient with its fingerprint and
its last proof, the last seal of each store, and **next (yours)**: the steps above still to do, with their commands.

## Sealing and opening

```text
brain vault seal STORE [PATH...] [--out FILE] [--adapter age|gpg]
brain vault open FILE [--out DIR] [--identity FILE|-]
```

- `seal` packs the store's content (its machine folders and tracked files, or the paths given) into a tar.gz with no
  user name in it, seals it to the store's recipients and writes `$BRAIN_HOME/vault/sealed/<store>/` with a manifest
  beside it (class, recipients and their fingerprints, counts, sha256). It refuses a `resident` or `secret` store, an
  unknown store and fewer than two recipients.
- A store is sealed to the root's recipients (those no scope node and no tenant names, filtered by their optional
  `classes`) plus those the nodes of its scope chain add (`vault: {recipients: [...]}` in `scopes.yaml`); a
  `tenant:<id>` store to its tenant's only (`vault.tenants`).
- `open` (yours only) opens with this machine's device key by default; `--identity -` asks for the recovery key,
  hidden as you paste it (age: checked for its shape, handed to age on its stdin, never written; gpg reads its key
  block itself); `--identity FILE` a key file. An archive is extracted into `--out`, refusing any path that would land
  outside.

## The spool: what leaves the machine, sealed, waiting for its remote

```text
brain spool push [STORE...] [--dry-run] [--json]
brain spool status [--json]
brain spool verify
brain health spool
```

The stores that leave the machine (the ledger, the usage, the session records; the transcripts later, with the
session archive) leave only sealed. Until a data remote exists (a NAS, object storage, a private dataset host), they
wait in a local spool, `$BRAIN_HOME/spool`, sealed and checked by hash. **It runs by hand**: no scheduled task runs it
until you add one.

- `push` takes the spool's set (`spool.stores` in config.json, else `ledger`, `usage` and `sessions`; each declared in
  `classes.stores`). A store whose content (its files' names, sizes and times) and recipients have not changed since
  its last push is skipped. Each other one is scanned for a secret's shape (a key's prefix, a token's form:
  `brain.secretscan.SHAPED`; the password heuristics are left out, since the engine's own JSON keys would trip them).
  A hit stops that store and names the file and line, never the value; so does a file that cannot be read. A binary
  file (a NUL byte in its first 8 KB: sqlite, an archive) is sealed unscanned. Then the store is sealed through
  `brain vault seal` to its recipients into `$BRAIN_HOME/spool/<store>/`, its manifest beside it, its sha256 and its
  recipients' fingerprints recorded in `spool.json`. A store whose class never leaves the machine (`resident`,
  `secret`: `brain.classes.decide(cfg, store, "offsite")`), an undeclared one and a file locked while it is packed
  fail that store; the other stores go on.
- Then it prunes (below), and with `spool.remote` set (a folder: a mounted share, a synced drive; a relative path from
  the brain's root) it copies each file that waits to `<remote>/<store>/`, with brain.vault's manifest beside it (in
  clear, as in `vault/sealed/`: the recipients' names and fingerprints, the counts, the sha256). The file's sha256 is
  checked against the index before the copy and on the copy; only then is it marked sent. A remote that is not
  reachable leaves them waiting. Without a remote, they stay in the spool.
- When the recipients change (a removed or rotated key), the next push seals each store again, since its recipients
  differ; a file that waits sealed to the old set is never sent, and a superseded snapshot of it is pruned.
  `brain vault reseal` does not rewrite the spool.
- Pruning keeps, per store, the newest 3 snapshots (`spool.keep`), sent or not, since a newer one holds the store. A
  file put with its own paths (the session archive's) is pruned only once sent, past the newest 3 of them.
- `push` exits 1 when a store or a copy failed (an unreachable remote counts), 2 when the index cannot be written (a
  newer brain's: nothing sealed; `--dry-run` only reads it and prints the plan). `verify` exits 1 on a missing or
  changed file.
- `brain health spool` gives the age of the last push without an error (`brain spool status` shows the last push,
  failed or not) and what waits. It warns when no push succeeded for 7 days (`spool.max_age_days`), or none ever did,
  or the last one had an error, and fails only when a waiting file is missing or no longer matches its sha256. Named,
  it says OFF while nothing was ever pushed and config.json has no `spool` block; with `--all` it is silent then.

For a caller (the session archive), `brain.spool.put(cfg, store, items)` seals the given paths into the spool as one
entry of kind `items`, after the same scan and refusals. It refuses an empty list, two items of the same file name (one
would overwrite the other when opened) and an item inside a store whose class never leaves the machine.

## The session archive: transcripts, scanned and filtered, then sealed

```text
brain session-archive run [--dry-run] [--max N] [--json]
brain session-archive status [--json]
brain health session-archive
```

The agents' transcripts (Claude Code's first: each session's `.jsonl` and its subagents'; other agents later, through
their adapters) are the episodic memory of every machine. They hold prompts, tool inputs and outputs, and sometimes a
secret, so they leave the machine only scanned, filtered and sealed, and never go to a git repo.

**Opt-in.** Nothing runs until `config.json` says so; no scheduled task is created (add one yourself when you want the
archive kept up without you):

```json
"session_archive": {"enabled": true, "resident": {"vendor-rows": "\\bvendor-feed\\b"}},
"classes": {"stores": {"session-archive": {"class": "sealed", "paths": ["$BRAIN_HOME/session-archive"],
                                           "to": ["offsite", "backup"]}, "...": "..."}}
```

A run:

1. takes each transcript quiet for 2 hours (`session_archive.quiet_minutes`; a live session waits for a later run)
   whose size or time changed since it was archived, 200 at most per run (`max_files`, `--max`; the rest wait);
2. **the residency filter**: a line a pattern of `session_archive.resident` (`{name: regex}`, matched against the line
   as it is written, JSON escapes included) matches is a row a data source forbids from leaving the machine: it is
   replaced by a stub (`{"type": "brain-archive-dropped", "why": "residency"}`) and counted under the filter's name.
   The engine names no source: the patterns are yours. A pattern that does not compile refuses the run;
3. **the secret scan**, fail-closed: the engine's patterns (`brain.secretscan`) drop the matching lines of each string
   value, and a line still holding a key's shape becomes a stub (`"why": "secret"`); then **gitleaks** reads the
   staged copies (`gitleaks dir`, else `detect --no-git` for an older one) with its default rules, `gitleaks:allow`
   marks ignored and no `GITLEAKS_CONFIG` or `.gitleaksignore` read: each line it reports becomes a stub, and a
   second pass must find nothing. **gitleaks absent** (one line says so), failing, or still finding something:
   **nothing is archived** (exit 2). A transcript is never archived unscanned;
4. **sealed**: the staged copies go into the spool as one entry (`brain.spool.put`, store `session-archive`), which
   scans them once more and seals them with `brain vault` to the store's recipients (two at least); `brain spool push`
   sends them to `spool.remote`. The staged copies in clear (`$BRAIN_HOME/session-archive/staging-*`) are
   deleted when the run ends, whatever its outcome; a run killed mid-way, or a file locked by an indexer or an
   antivirus, can leave them: the next run removes them first, and `status` and `brain health session-archive` warn
   while they are there. The store must be declared in
   `classes.stores` (sealed), or the spool refuses it;
5. **the index**, `$BRAIN_HOME/session-archive/index.json`: by session record (`sr-<start date>-<first 8 characters of
   the session id>`, the SR's id), each session's id, project folder, machine of origin, its place in the tree when
   `brain sessions` knows it (`host_id`, `parent`, `role`), and per file its source, fingerprint, lines, what the
   filter and the scans dropped, and the sealed file in the spool. A transcript that grows again (a resumed session) is
   archived again whole at the next run.

`--dry-run` lists what would be archived and what the filter and the scans would drop (gitleaks still runs, over copies
in a temporary folder deleted after); it seals nothing and writes no index. The desktop app's session metadata (its
turn reports, reminders, prompt snapshots, connectors) is never read here. `brain health session-archive` warns when
gitleaks is missing or no run sealed anything for 7 days (`session_archive.max_age_days`); it says OFF while the
archive is not enabled, and with `--all` it is silent then.

## The apps' secrets: sealed per machine or shared, opened at a launch

```text
brain secrets status [--json]
brain secrets seal NAME [--machine|--shared] [--adapter age|gpg]
brain secrets env [--for APP] VAR=NAME...
brain secrets import NAME... [--shared] [--keep]
brain secrets reseal [--apply]
```

What an app needs to start (a broker's password, an API key, a push key) is one sealed file per secret, in one of two
scopes, with a manifest beside it (`<name>.age.json`: its scope, its recipients' names, kinds and fingerprints, when it
was sealed, the sealed file's sha256; never the value, never a hash of it):

- **machine**: `$BRAIN_HOME/vault/secrets/<name>.age`, sealed to this machine's device key and the recovery key (and
  the hardware keys), never in git. What only this machine uses: the passwords of its own broker on 127.0.0.1.
- **shared**: `secrets/<name>.age` in the brain's repo, sealed to every device key and the recovery key (the
  recipients of the store `app-secrets` when `classes.stores` declares it, class `confidential`; else the root's),
  carried to every machine by `git pull`. What every machine uses: an API key, an app's push key. A machine removed
  later still opens the copies in git's history: removing it means new values for the shared secrets, then a re-seal.

A name is one secret: sealing it in the other scope is refused. A launch asks by name, the machine's scope first.

**Sealing** needs no secret. `seal` reads the value on its standard input from a pipe (an installer that draws a
password pipes it straight in: nothing on a command line, nothing printed), or asks it twice, hidden, in a terminal
(never in an agent's session); its trailing line end is dropped; an empty value, a mismatch, a value over 64 KB or not
UTF-8 is refused. The sealed file and its manifest replace the old ones at once. age reads the value on its standard
input and writes the value it opens to its standard output: no file in clear (gpg, the fallback, goes through a private
temporary folder, removed after).

**Opening at a launch** is the vault's one unattended opening of a store's content: `brain secrets
env` opens the names it is given with this machine's device key (then its previous one during a rotation) and prints
`{"v": 1, "values": {VAR: value}, "missing": [VAR], "errors": {VAR: why}}` on its standard output, which must be a
pipe: a console is refused, so a value never reaches a screen (a terminal that hands programs a pipe, as Git Bash's
mintty does without winpty, is not seen as one: never run it there by hand). A launcher reads it, sets the values in the environment
of the process it starts, and of no other. `brain up` does the same for a stack that declares `secrets: {VAR: name}`
(brain.stacks), and never shows the output of such a stack's failed start (it may echo what it was given). The key is
read from 0.11.0 on: an engine up to 0.10.0 refuses it, and with it every stack of the registry, so declare it once
every machine runs 0.11.0 or later. Every opening is one line of `$BRAIN_HOME/vault/opens.jsonl`: the time, the name, its scope, the
launcher's `--for` (an app, a stack), whether an agent's session variable was set, and the outcome; never a value.
Each seal is a line there too (`action` seal or reseal, `replaced` when it took the place of a value), so a value an
agent's session replaced shows. A name sealed in both scopes (another machine pushed a shared secret of a machine
secret's name) is refused at a launch and named by `status`: remove one.

- A launch started from an agent's session opens too (the app an agent launches gets its secrets), and says so in the
  log. The guard refuses `brain secrets env` typed in an agent's tool call, like every program that decrypts (T05).
- **The limit.** One user account is not a barrier between its own processes: the device key's keystore entry opens
  for any process of the owner's session (the daily canary uses it unattended), and a process may read another's
  environment. What the sealed store gives: nothing in clear on disk, in a backup, a synced folder or a copied profile;
  one key per machine; every opening in one place; no value in a terminal or a transcript; a lost machine cut off by
  removing its recipient. A hard barrier against agents is a separate account that alone holds the key (a hub service
  account), not this.

**Migrating the plain store.** `brain secrets import NAME...` (your own terminal: it reads a stored secret) takes each
plain file of the old store (`$BRAIN_SECRET_<NAME>`, else `$BRAIN_HOME/secrets/<name>`), seals it, opens it back to
compare, then deletes the plain file (`--keep` leaves it). Then remove the user variables the launchers fell back on.

**Verifying.** `brain secrets status` decrypts nothing: for each secret, its scope, its recipients against its scope's
current ones (`missing`: a recipient that cannot open it yet; `gone`: one no longer declared), whether this machine's
device key is among them, and this machine's last opening of it. It exits 1 while one is to re-seal or has no manifest.
That this machine's key opens what is sealed to it is the daily canary's proof (`brain health vault`).

**Enrolling a machine.**

1. On the new machine, in your own terminal: age installed, then `brain vault device init` (its keystore below); it
   prints the public `age1...` key and the line that declares it.
2. Declare it in a PR: `brain vault recipient add <machine> --kind device --age age1... --host <machine> --write`;
   merge, pull on each machine.
3. On a machine already enrolled, in your own terminal: `brain secrets reseal --apply` (it opens each shared secret and
   seals it to the new set), then a PR with the re-sealed `secrets/` files. As for the sealed files, a secret keeps its
   recovery key until the new one was drilled on this machine.
4. On the new machine: `git pull`, `brain vault canary`, `brain secrets status`: every shared secret says `here`. Its
   machine secrets come from its own installers (the hub's bus: `bus\install.ps1 -Apply` draws its passwords).

**Where each machine keeps its key.** The vault seals to public keys, so machines with and without a TPM mix in one
brain: where each keeps its private half is its own business, and `brain vault status` says which keystore it uses
and why.

| Machine | Keystore |
|---|---|
| Windows | `wincred` (Credential Manager, DPAPI, this machine only) |
| macOS | `keychain` |
| Linux with a desktop | `secret-service` (`secret-tool`: GNOME Keyring, KWallet) |
| Linux with a TPM2, without a desktop | `systemd-creds` (systemd 256 to 263, `systemd-creds --user`): the key encrypted into `$BRAIN_HOME/vault/creds/device.cred`, bound to the TPM2 and to systemd's host key |
| Linux without a desktop nor a TPM2, a container | none by itself: `file`, with `BRAIN_VAULT_IDENTITY_FILE` naming a key file readable by you only (mode 600) on an encrypted disk (the vault's key only, not the message keys), or `systemd-creds` on the host key alone, named with `BRAIN_KEYSTORE` |

#### The keystore is chosen by itself

No variable to set. In this order:

1. `BRAIN_KEYSTORE`, when set, names it: your override (`wincred`, `keychain`, `secret-service`, `systemd-creds`,
   `keyring`).
2. `BRAIN_VAULT_IDENTITY_FILE`, when set: the file you mount.
3. **The keystore this machine's key was created in** (`device.json`; `stream/key.json` for the message keys). A key is
   never looked for elsewhere because a desktop is closed or a program was installed since, and a key made with
   `BRAIN_KEYSTORE` set is found once the variable is gone.
4. For a first key, the system's own: Credential Manager, the keychain; on Linux the Secret Service when a desktop is
   there, then `systemd-creds` when systemd is 256 to 263 and can use a TPM2, then the Python `keyring` package when it
   has a desktop's keyring behind it (not the Secret Service just refused for having no keyring to write to).
5. None: the commands that need a key stop, and say what is missing.

"A desktop is there" means that a Secret Service answers **and** has a keyring to write to, or that a graphical session
can create one (`DISPLAY`, `WAYLAND_DISPLAY`). `secret-tool` installed on a server is not a desktop: no service answers
it, or one that can keep nothing (gnome-keyring without a session).

**Without a TPM2, nothing is chosen for you.** systemd would then seal the key with its host key alone
(`/var/lib/systemd/credential.secret`), a file of the same disk: whoever holds the disk, or a backup of it, holds both.
And it says nothing: `systemd-creds` exits 0 either way, and drops `--with-key` for an ordinary user. So the brain reads
the header of each entry it has just made, and refuses one sealed without the TPM2, unless `BRAIN_KEYSTORE` names
`systemd-creds`: that accepts the host key, on an encrypted disk for instance. `brain vault status` says which one seals
the device key, and what else binds it: a signed PCR policy, and from systemd 262 the chip's storage root key pinned
into the entry (`TPM2 and host key (pinned SRK)`). `systemd-analyze has-tpm2` (`systemd-creds has-tpm2` before systemd
257) says what systemd lacks to use a chip: often the `libtss2` libraries.

**A systemd newer than the brain knows.** The brain knows the header of each kind of entry systemd 256 to 263 writes
(`src/shared/creds-util.h`); systemd 262 gave a user's entry with the TPM2 a new id. On a newer systemd it does not
choose `systemd-creds` by itself, since it could not tell that the TPM2 seals a key there; `brain vault status` says so.
A key already there keeps opening. A new entry under a header the brain does not know is refused as such, and the entry
it would replace is left as it is; `BRAIN_KEYSTORE` naming `systemd-creds` accepts it, as it accepts the host key alone.
A brain that knows that systemd's headers chooses it again.

**Going back to 0.12.0 or before** on such a machine: those engines look in `systemd-creds` only when `BRAIN_KEYSTORE`
names it, and say "no keystore" or "no device key" otherwise. Set `BRAIN_KEYSTORE` to `systemd-creds` there, and make no
new key: the one you have opens.

`systemd-creds` works without a session and without a terminal: a user timer opens the key, once lingering is on
(`loginctl enable-linger`) so that the timer runs while you are logged out.

## Once a year: the drill

```
brain vault drill recovery
```

Type or paste the secret `AGE-SECRET-KEY-...` line from the current paper (`AGE-SECRET-KEY-PQ-1...` once the keys are
post-quantum, not the sheets marked old) at the prompt (not the public `age1...` key), then
Enter. Nothing shows as you paste: the key is hidden, like a password, so it stays out of the screen and the
terminal's scrollback.
The recovery canary must open and match its digest; `state.json` records the date and the health warning goes away.

## Changing the recipients: rotation and re-sealing

A sealed file opens with the keys it was sealed to, and with no other. When the recipients change, the sealed files
this machine keeps (`$BRAIN_HOME/vault/sealed/`) are sealed again to the new set:

```
brain vault reseal            # the plan: each file whose recipients are not its store's current ones
brain vault reseal --apply    # open each with this machine's device key, seal it again, replace the old copy
```

An old copy is replaced only once the new one has opened with this machine's key (when it is one of its recipients) to
the same content.

`--apply` decrypts each file: it is the owner's, in their own terminal, never an agent session's (T05).

`brain vault status` lists those files ("to re-seal"), and `brain health vault` fails while a removed or replaced key
still opens one. It only warns when a new recipient cannot open one yet. A copy already sent elsewhere (a remote, a
NAS, a backup) stays readable by the keys it was sealed to: seal it again where it lives, or delete it there.

Each store keeps its floors on its own: two distinct keys at least, and a recovery key for the owner's stores (a
tenant's or a scope's key does not count for them). `recipient remove` refuses what would break them, and `reseal`
leaves a file as it is rather than seal it under them. A key keeps its proofs, not its name: once a recipient gets a
new key (`--replace`), its canary and drill start again, and `reseal` keeps the old recovery key on a file until a
recovery key of its store has been drilled.

**Rotating this machine's key** (a suspect key, a yearly habit), in your own terminal:

1. `brain vault device init --rotate`: a new key goes into the keystore. The previous one is kept beside it
   (`brain-vault/device-previous`) and still opens what was sealed to it. The command prints the new public key and
   its line: `brain vault recipient add <name> --kind device --age age1... --host <name> --replace --write`.
2. Declare it in a PR: `--replace` gives the name its new key (its kind, classes and why stay). Pull it on this
   machine. The name stays through a rotation: a new name would leave the old one declared, a key nobody holds.
3. `brain vault reseal --apply` and `brain secrets reseal --apply` (the previous key opens, the new set seals), then
   `brain vault canary`.
4. `brain vault device forget-previous`: it deletes the previous key. It refuses while config.json still declares the
   old key (under any name), or a sealed file or an app's secret waits on a re-seal (`brain secrets reseal --apply`). A
   rotation that fails midway puts the keystore back as it was; one killed midway is put back by the next `--rotate`.

## Every key to post-quantum: one sitting

age has two classes of keys. **Classic** ones (`age1...`, 62 characters) are what age made before 1.4. **Post-quantum**
ones (`age1pq1...`, about 1960 characters; the secret line starts with `AGE-SECRET-KEY-PQ-1`) come with age 1.3
(`age-keygen -pq`) and are what a plain `age-keygen` makes since age 1.4: a file sealed today to a classic key could be
opened one day by a quantum computer. age refuses the two classes in one file, so one new key beside the old ones would
stop every seal. The brain therefore keeps a vault in one class:

- `brain vault seal`, `brain secrets seal`, the spool and both re-seals refuse a mix before anything is written, and
  name the key to change: the one whose class is not the recovery key's. `recipient add` refuses the key that would
  make a mix, `brain check --all` a `config.json` that holds one;
- `brain vault device init` (and `--rotate`) makes a key of the vault's class, whatever this machine's age does by
  default;
- `brain health vault` and `brain vault status` warn before it breaks: age 1.4 or later on a machine of a classic
  vault, or an age before 1.3 in a post-quantum one.

Every key moves together, the paper one included, and nothing is sealed twice. The plan is safe anywhere, it reads only:

```
brain vault reseal --pq
```

**Before you start** (allow half an hour):

- age 1.3 or later on every machine of the vault (`age --version`), and the same release of the brain on each;
- two sheets of paper and a pen;
- a working copy of your brain's repo on a branch of its own (`git worktree add ../brain-pq -b vault-pq`), where the new
  public keys will be written: open your terminal there. It must be your own terminal (on Windows, PowerShell rather
  than Git Bash, which cannot hide what you type), never an agent's session.

**The sitting**, with one machine:

1. Run `brain vault reseal --pq --apply`. It puts this machine's new key in the keystore (the old one stays beside it),
   then stops at a hidden prompt and waits for your paper key.
2. Open a **second** terminal, offline if you can, and run `age-keygen -pq`. Write the line that starts with
   `AGE-SECRET-KEY-PQ-1` on both sheets, with the date. Ignore the long public key: the brain computes it. Read your
   paper against the screen once, then clear the screen and close that terminal.
3. Back in the first terminal, type the line **from the paper** and press Enter. Nothing shows as you type. This is
   the test of your paper: one wrong letter is refused, nothing has changed, and you run the same command again.
4. The rest is automatic: a trial seal opened with the new keys, then `config.json` with all of them at once, the
   canary, the recovery key's drill, then each sealed file and each app secret sealed again. An old copy is replaced
   only once the new one has opened. The last line says that everything is sealed to the new keys.
5. Have the branch merged by a pull request (`config.json`, and `secrets/` when you have shared secrets: public keys
   and sealed files only), then `git pull` in your usual folder.
6. In your usual folder, in your own terminal: `brain vault canary`, `brain health vault` (it must say OK), then
   `brain vault device forget-previous`, which deletes this machine's old key. It refuses while anything still waits.
7. Put the two new sheets in their two places. Write **old** on the old sheets and keep them: they still open what was
   sealed before and lives elsewhere (a backup, a remote, the spool, git's history).

**With several machines**, the new keys are gathered first, since they are declared together:

1. On each machine but one, run `brain vault reseal --pq --apply`: it makes that machine's key, prints a line
   `<machine>=age1pq1...` and stops there. That line is public: send it to yourself as you like. Note the short
   fingerprint printed with it. Do the rest the same day: that machine goes on with its old key until then.
2. On the last machine, run the sitting above with one `--key <machine>=age1pq1...` per other machine (a hardware key's
   or a person's new public key is given the same way). Its step 4 prints each key's fingerprint: compare them with
   your notes before the pull request. One that differs is not your machine's key: stop, and do not merge.
3. Once the pull request is merged, on each other machine: `git pull`, then `brain vault reseal --pq --apply` again. It
   asks for the new paper key (each machine records its own drill), seals again what that machine keeps, and finishes
   with `brain vault device forget-previous`.

**If it stops** (a power cut, a closed window, a typing error): run the same command again. It looks at what is done and
goes on from there; the paper key is asked again when its step was not over. At every moment what is sealed still opens
here: the old device key is never deleted by the move, and `config.json` never holds a mix.

What it does not touch: the message keys (`brain msg key init`; a body is sealed by class, [messages.md](messages.md),
« Post-quantum keys »), and the spool's files: the next `brain spool push` seals each store again, while an archive
already waiting there keeps the keys it was sealed to.

## A lost or exposed key

- **A lost machine**: take its recipient out (`brain vault recipient remove <name>`, the plan, then `--write` in a PR),
  then `brain vault reseal --apply` on each machine that keeps sealed files. Open its sealed copies elsewhere with the
  recovery key (`brain vault open FILE --identity -`). What was already sealed to the lost machine stays readable by
  its key: the lost machine's disk encryption is what protects it.
- **An exposed device key**: rotate it (above). On a machine that is gone, remove its recipient and delete its keystore
  entry (Windows: `cmdkey /delete:brain-vault/device`).
- **A device key that does not open** (`brain vault status` and `brain health vault` say why). It is not a lost key
  yet: nothing is created over it.
  - A Secret Service that does not answer, or a locked keyring (a timer, ssh): open the desktop's session, then retry.
  - A `systemd-creds` entry: it opens only on the machine, with the chip and for the user that made it. A TPM2 cleared
    in the firmware, a disk moved to another machine, `/var/lib/systemd/credential.secret` lost or a user whose id
    changed is the end of that key. The `libtss2` libraries removed, or the chip turned off: put them back, and it
    opens again. An entry sealed by systemd 256 or 257 is also bound to the Secure Boot state
    (PCR 7): undo a change of its settings or keys, and it opens again.
  - Once you give it up, delete its entry yourself (`$BRAIN_HOME/vault/creds/device.cred`, and `device-previous.cred`
    if there is one; `stream-msg.cred`, `stream-msg-previous.cred` and `stream-sign.cred` for the message keys, then
    `brain msg key init`), then `brain vault device init`, and declare the new key (`brain vault recipient add <name> --kind
    device --age age1... --host <name> --replace --write`, a PR). What was sealed to the old key opens with the
    recovery key, or on another machine among its recipients.
- **The recovery key exposed or lost**: create a new one (step 3; `age-keygen -pq` when `brain vault status` says the
  vault's keys are post-quantum, `age-keygen -pq=false` when they are classic and age is 1.4 or later) and declare it (`recipient add recovery --kind
  recovery --age age1... --replace --write`, a PR), then `brain vault canary` and drill it (`brain vault drill
  recovery`, with the new paper). Only then does `brain vault reseal --apply` move the copies off the old key: it
  refuses while the new one is not drilled, so a mistyped paper key never becomes the only way back.
- **A revoked heir, a member leaving a tenant**: `brain vault recipient remove <name>` (it refuses while
  `vault.tenants` or a scope still names them: take them out there first), then `brain vault reseal --apply`.
- **A private key pasted into `config.json`** by mistake: `brain check --all` refuses it; remove it and treat the key
  as exposed.

## gpg, the fallback

The same commands with gpg: the device key is generated in a fresh temporary home, exported into the keystore
(base64), and imported into another temporary home for each opening, the home and its agent removed after. Recipients
are armored public key files (`--recipient-file`), so no keyring is touched. Git for Windows' gpg (MSYS) takes its home
as `/c/...` and needs a short path for its agent's sockets: the vault handles both.

## Where things are

| Path | What |
|---|---|
| `config.json` `classes` | the stores, their class, paths, exits and waivers |
| `config.json` `vault` | the recipients (public keys), `min_recipients` (2), `canary_hours` (26), `adapter`, `tenants` |
| `$BRAIN_HOME/vault/device.json` | this machine's device key: name, adapter, public key, keystore, date; `v` 1 through `brain.stateio` (a backup in `device.json.bak`; a newer brain's file stops `device init` and `forget-previous` before the keystore is touched) |
| `$BRAIN_HOME/vault/state.json` | the canaries (sealed, opened, digest, error), the drills, the last seal of each store; `v` 1, read and written through `brain.stateio` (a backup in `state.json.bak` before each write; an unreadable file set aside, never reset; a newer brain's state read-only: [formats.md](formats.md)) |
| `$BRAIN_HOME/vault/canary/` | one sealed nonce per recipient |
| `$BRAIN_HOME/vault/sealed/<store>/` | the sealed copies and their manifests (`resealed` once sealed again) |
| `config.json` `spool` | optional: `stores` (the spool's set), `remote` (a folder), `keep` (3), `max_age_days` (7) |
| `$BRAIN_HOME/spool/spool.json` | the spool's index: each sealed file's store, kind, sha256, bytes, when put and sent; the last push; `v` 1 through `brain.stateio` |
| `$BRAIN_HOME/spool/<store>/` | the sealed copies waiting to leave, each with brain.vault's manifest |
| `$BRAIN_HOME/vault/secrets/` | the apps' machine secrets, each `<name>.age` and its manifest (`brain secrets`) |
| `secrets/` in the brain's repo | the apps' shared secrets, sealed, each with its manifest |
| `$BRAIN_HOME/vault/opens.jsonl` | one line per opening of an app secret: time, name, scope, for whom, agent or not; never a value |
| `$BRAIN_HOME/vault/creds/` | the `systemd-creds` keystore's encrypted entries (Linux) |
| the OS keystore, `brain-vault/device` | the device key itself: never on disk in clear, never printed |
| the OS keystore, `brain-vault/device-previous` | during a rotation or the move to post-quantum keys: the replaced key, until `forget-previous` |
