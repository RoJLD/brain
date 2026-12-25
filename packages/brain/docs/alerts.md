# The alerts: what another alerting tool must read and answer

(The code is `brain/alerts.py`, its settings the `alerts:` of a project in `projects.yaml`.)

`brain alerts` gathers each project's open alerts, and `brain alerts --all --notify`, run by a schedule, sends what
changed since the last pass. This page is the contract around that command: what comes in, what goes out, and what the
rest of the brain reads from it. A tool that takes the same input and leaves the same files can take the place of the
pass without a change to its writers; section 5 says what its readers lose, section 6 how to do it.

```text
writers ── alert events ──> [ the alerting tool ] ── state.json, history ──> brain status, the cockpit, the dead-man
                                      └── brain notify (or its own channel) ──> the owner
```

`$BRAIN_HOME` is `~/.brain` when the variable is not set.

## 1. In: the alert events

Every writer (a monitor, a watchdog, `brain alerts raise | resolve`, `brain.alerts.emit`) appends one JSON object per
line, of kind `alert` of `schemas/event.schema.json` (the contract `event`, `v` 1):

```json
{"v": 1, "kind": "alert", "at": "2026-12-20T08:15:00Z", "host": "workstation", "project": "lab", "task": "nightly-copy", "key": "freshness:prices", "severity": "warn", "state": "open", "source": "watchdog", "message": "the last copy is 26 h old"}
{"v": 1, "kind": "alert", "at": "2026-12-20T09:02:00Z", "host": "workstation", "project": "lab", "task": "nightly-copy", "key": "freshness:prices", "severity": "info", "state": "resolved"}
```

| field | rule |
|---|---|
| `v`, `kind`, `at`, `host`, `task`, `key`, `severity`, `state` | required; `at` in UTC; `task` 200 characters at most |
| `key` | the alert's stable id within the project, without a space, 200 characters at most: every event of one alert carries the same one |
| `severity` | `info`, `warn`, `error` or `critical`: the level it is sent at |
| `state` | `open` or `resolved` |
| `project` | optional in the schema, needed here: the project's name in the registry. An event without it, or with another name, is shown nowhere |
| `message`, `source`, `link`, `code`, `pid` | optional; the message is one line of 500 characters at most, `source` has 100, `link` 500 |

**To write one**, call `brain alerts raise | resolve` or `brain.alerts.emit`, or append to a file of your own that the
project names under `alerts: events:`. Never append straight to a file of `$BRAIN_HOME/ledger`: every program of the
machine shares it, and the brain writes there under an exclusive lock (`exec.lock` in that folder), without which lines
are lost or mixed on Windows.

**To read them:**

- the ledger, `$BRAIN_HOME/ledger/alert-<yyyy-mm>.jsonl`, by the month of `at`: this month's file and the one before;
- the paths under the project's `alerts: events:`, a list or one string, relative to the project's root, with `~` and the
  environment variables expanded. A folder is read with its subfolders, its `*.jsonl` files only; a file is read whatever
  its name; both whole, whatever the month. A path that is missing or a file that cannot be opened is named under
  `unread` (section 3), and closes nothing;
- for a project with `alerts: events:`, the `resolved` lines of the older ledger files too, and those alone: an alert
  opened in the project's own file, read whole, and resolved in the ledger stays closed once that line is two months
  old.

A line that is not JSON, that is about another project or that has no readable `at` is skipped. A writer adds no key
outside the schema's list, one list for the three kinds of event (`alert`, `error`, `exec`); a reader keeps a line with
a key it does not know, since keys are added while `v` stays 1.

**The fold.** The events of all these files are put in the order of their `at`, and the latest of a key decides: `open`,
it is open at that severity and with that message; `resolved`, it is closed. At the same `at`, the one read last decides:
the lower line of a file, and the project's own files after the ledger's. Its `since` is the first `open` after the last
`resolved`. An older line is never rewritten. An alert that no file read still holds is closed too, and said
« expired, never resolved », not resolved: a writer of the ledger raises again, at least once a month, one that must
stay open. When a file could not be read, an alert the others tell nothing of stays open, an error event's too: its last
event may be in that one. If the file will not come back, `brain alerts resolve KEY` closes the alert.

**The error events** open alerts too. A line of kind `error` (`task`, `code` and `severity` required), in
`$BRAIN_HOME/ledger/error-<yyyy-mm>.jsonl` or under the same paths, opens the alert `error:TASK:CODE` at its severity,
each run of spaces in it written `-`. Its text is `TASK: error CODE: <details>`, when `details` is a string; `message` is
not read for this kind. Nothing resolves it by name: it closes 24 hours after its last event, or as soon as a later event
of kind `exec`, of the same project and task, has `exit` 0 (`$BRAIN_HOME/ledger/exec-<yyyy-mm>.jsonl`, what `brain timed`
writes, or the same paths).

`brain alerts` has other sources, which it measures itself (the scheduler, the stacks, the code index, the audit, the
checkouts...). They are its own work, not this contract: a replacement chooses what it watches.

A task of `alerts: tasks:` is left to the machines its schedule names. When the project's `schedules:` declares one of the
same name whose `machines:` names other machines and not this one, the task is left out here, and an alert it had open
closes. It is judged here all the same when:

- nothing says that it runs elsewhere: no schedule of that name, no `machines:`, a `schedules:` that cannot be read;
- it runs here: found in the project's `alerts: scheduler:` folders, or put on this machine by `brain schedule install`
  and not removed yet;
- its `ledger:` runs on another machine are read here, through an `events:` path the two share, or may be, that path not
  being readable now or being an empty folder (a share that is not mounted);
- its `machines:` names none of the machines of config.json's `hosts:`, when that lists some, or only machines that run
  no schedule (`schedules: false` there).

So a machine that a schedule names must hold the project and run its own `brain alerts --notify`, or have its runs read
here: otherwise no machine tells that the task stopped. Without `hosts:`, a name mistyped in `machines:` leaves the task
out everywhere: `brain schedule list` prints the names (« not for this machine (machines: ...) »).

## 2. The settings

Under a project's entry of `projects.yaml`, `alerts:` holds `scheduler`, `exits`, `tasks`, `stacks`, `files`, `events`
and `levels`, or it is the name of a YAML file, relative to the project's root, that holds them. The head of
`brain/alerts.py` says what each does, with an example. A replacement honours two of them, or says that it does not:

- `events:`, where a project's events are (section 1);
- `levels:`, a source's level instead of its default. The source is the brain's name for it, not the event's own `source`:
  for everything in section 1 it is `events`, so `levels: {events: warn}` replaces the severity of every event of the
  project.

## 3. Out: the open alerts

`brain alerts [--project P | --all] --json` prints:

```json
{"projects": [{"project": "lab", "found": true, "open": 1, "counts": {"warn": 1},
               "alerts": [{"project": "lab", "key": "freshness:prices", "level": "warn", "source": "events",
                           "subject": "nightly-copy", "message": "the last copy is 26 h old [watchdog]",
                           "since": "2026-12-20T08:15:00Z"}],
               "last_pass": "2026-12-20T08:30:00Z"}],
 "quick": false}
```

- `counts` holds only the levels that have an alert. An alert has `since` and `code` only when they are known. `last_pass`
  is null before a first pass. The project that declares this machine's alerts pass also has `pass`, the dead-man's word.
- `unread`, only when something could not be read: `{"stack": "project site: stacks file x.yaml not found"}`, each
  source with why. The open alerts of a source that was not read are the last pass's, unchanged, whatever the reason: an
  error, a timeout, a file that is not on this machine, a repo that is not (named only when it keeps an alert, and
  known by the folder it is listed by), `--quick` (which `quick` says). A `stacks:` file that does not load leaves its own
  project's stacks unread, and opens the alert `stacks:unreadable` there (`warn`, or the level of `stack`); a stack name
  that two projects declare does so for both. The other projects' stacks are read (`brain.stackreads`), and the code
  index too when a stack that was read declares `index:`. An empty list with an `unread` is not « all is well ».
- `{"project": ..., "found": false}`: the project's folder is not on this machine. An `error` in place of the alerts: the
  project's `alerts:` setting is wrong, or its reading broke. Neither is « no alert », and a pass leaves the state of
  both as it was.
- `--notify` adds `notify`, the lines the pass printed.
- `--fail-on LEVEL`: exit 1 when an alert of that level or above is open. Exit 0 is not « all is well »: a project not
  found or in `error` counts as nothing, a source under `unread` counts for the alerts the last pass left open, and a
  `--notify` pass that finds another one running is skipped: it says so on
  stderr, prints nothing on stdout, not even the JSON, and exits 0.

This document is the engine's own and carries no version: a program that must survive an upgrade reads the events and
the state below, which do.

## 4. Out: the pass

A pass compares the open alerts with the last pass and sends:

- an alert that is new, whose level rose, or whose last send did not go (`failed`, `unset`, `throttled`,
  `not sent: ...`), at its level;
- `resolved: ...` at `info` for one that closed, only when its last send was delivered or held by a quiet, and then
  whatever left less than the throttle ago (held in its turn, the quiet's sum-up says both); `expired, never resolved: ...` for one whose event left the two months of the ledger (section 1).
  When the project's `notify:` cannot be used, the alert waits in the state and is closed, and said, by the first pass
  that can.

An alert whose source was not read has not closed: it stays in the state as it was, sent again only if its last send
did not go, and it closes at the first pass that reads its source and does not find it. Nor is one rung again because
the file that closed it is not read. While an event file or a declared path is missing, an alert is left out when the
history below says that a pass sent it after its last `open` line, or after its failed run ended, and that a pass closed
it since (`unread` names it under `events`). So is `unproven`, or `silent`, for a task whose `ledger:` names its proof,
when no run of it was read: it may be there (`unread` names the task under `ledger`). A task the scheduler itself says
never ran is `unproven` all the same. While a task is left out, each path that is not read has an alert of its own,
`events:unreadable:<path>` (source `ledger`): at `info`, then, after a day, at `warn` or the level of `ledger`. A path
that comes back within the day has rung nothing above `info`; one gone for good is told once, and stays open until it is
back or out of the settings, or until each task it names is proven. Once it is told, a task it does not name rings on
its own. Declare the folder of a share, not its files: each path declared has its own alert. Everything else rings: a line written after that send, even one that the missing file
closed since, and a task whose last run read is too old. `brain alerts resolve KEY`
closes one whose source will not come back, whatever the source (a checkout git still cannot read is then said at
`info`). It holds for that one time: found again by its source, the alert is open again.

What became of a send is the alert's `sent`: `delivered`; `failed`, `unset` (a channel's variable is not set) or
`not sent: ...` (the project's `notify:` cannot be used), sent again by the next pass; `throttled` (the same key went at
the same level less than `throttle` minutes ago, 60 by default), tried again by each pass until it goes; `held` by a
quiet, `no-route` or `off`, which wait for the alert to rise or to reopen.

So an alert that closes and opens again within the throttle is sent once the throttle is over, if it is still open. One
that never closed, whose level fell and rose again within the throttle, is not sent twice: when the last message about
it said this level or a higher one, nothing more is due. When it said a lower one, the state keeps that level, with the
alert's present message, and the next pass finds the alert risen again (`brain.alertthrottle`).

A pass is also what sends the messages that wait, whoever sent them first:

- **the outbox** (`brain.outbox`): a message of `brain notify` that surely did not leave (the connection refused, an
  unknown host, HTTP 429 or 503). A pass tries it again once its wait is over (`brain.notify.replay`), and nothing else
  does; the wait doubles up to 6 hours, and after 12 tries or 7 days the pass gives the message up and says so. After a
  timeout or another error the message may have gone: it is not kept. A message whose project has another id now (an
  alias, a merge) leaves under that one, unless a newer message of the same key did; one whose project left the registry counts its tries, says why, and is given up
  like the others;
- **the sum-up of a quiet** (`brain quiet`): what was held is sent once the quiet has ended (`brain.quiet.release`), by a
  pass or by `brain quiet`, alone or with `--off`. It says nothing of an alert that a newer message has told (a
  `critical` one leaves during a quiet), and names at most 25 lines: the alerts still open first, by their level.

A blocking question about a rule or a note is sent as a pointer that names no project. It waits in both like any other
message: the project that asked is kept beside it (`via`), its pass sends it, and the message still says nothing of it.

Then it writes two things.

**`$BRAIN_HOME/alerts/state.json`** (the contract `state-alerts`, `v` 1, left unwritten; a file of a higher `v` is never
overwritten, and the pass sends nothing rather than send without a record):

```json
{"lab": {"open": {"freshness:prices": {"level": "warn", "since": "2026-12-20T08:15:00Z",
                                       "message": "the last copy is 26 h old [watchdog]", "source": "events",
                                       "subject": "nightly-copy", "sent": "delivered"}},
         "last_pass": "2026-12-20T08:30:00Z"},
 "_pass": {"at": "2026-12-20T08:30:00Z", "host": "workstation", "unset": [], "clock": {"boot": 1797750000, "awake": 5400}}}
```

- one key per project, its open alerts by key and the time of its last pass; an alert's `since` is its last opening. A
  run of spaces in an alert's key is written `-`, and is read so in a state another tool left;
- `_pass`: the machine's last pass: when, where, the notification variables that were not set, and the machine's clock:
  `boot`, when the machine started, in seconds since 1970; `awake`, how many seconds it has been awake since, sleep left
  out. The dead-man counts the awake time only, so a night asleep is not a silence; with `{}`, where the clock cannot be
  read, it counts all the time that passed.

**`$BRAIN_HOME/alerts/alert-<yyyy-mm>.jsonl`**: the history, one event of the schema above for each alert sent or tried
again, and for each one closed (an expired one too, `resolved` with a message that says it). It is there for a person or
a tool of yours, and `brain alerts` reads it for one thing: what the passes have closed, while an event file is not read
(`brain.alertdoubt`). A change it cannot take is said in the pass's lines, and the state is written all the same.

## 5. Who reads what

| reader | reads | without it |
|---|---|---|
| `brain schedule list`, `brain status`, the SessionStart health hook (`brain.schedule.last_pass`) | `_pass` | the dead-man says the pass is SILENT after two cadences |
| `brain alerts`, `brain status`, the cockpit (`brain.status.alerts_of`) | a project's `last_pass` and `open` | the last pass is unknown; a source that cannot be read loses its last known alerts (each alert's `source` says whose it is) |
| `brain alerts`, `brain status`, the cockpit, while an event file or path is not read (`brain.alertdoubt`) | the history | an alert closed on a line of that file is rung once more |
| `brain migrate` (`brain.migrations`) | the file's `v` | nothing to migrate |

`brain status` and the cockpit compute the open alerts themselves, through `brain.alerts`, on each display: they do not
read a replacement's findings. For them to show there, the replacement writes them as alert events (section 1).

Two readings are refreshed by the scheduled command and only read elsewhere: the green pull requests
(`$BRAIN_HOME/cache/green-prs.json`, by `brain alerts --all` without `--quick`) and the folders to tidy that `brain
check` prints (by `--notify`; `brain tidy` measures them too).

## 6. To replace the pass

1. Read the events of section 1 and fold them by key.
2. Send each change once, by a channel of your own or by `brain notify send --project P --level L --key KEY --json`. With
   `"queued": true` the outbox has the message and step 3 sends it; a `failed` that is not queued is yours to send again.
   Its exit code is 1 when every channel failed or is not set up, and 0 otherwise, also when nothing left: `status` says
   `delivered`, `no-route`, `held`, `throttled`, `off` or `dry-run`.
3. Send what waits (section 4): `brain quiet` before your sends for the sum-up, and for the outbox, which no command
   sends, this after them, with the engine's own Python and the channels' variables set:

   ```python
   from brain import notify, projects
   for line in notify.replay(projects.load()):   # the whole registry: a message of a project left out goes on waiting
       print(line)
   ```

   `brain.notify.replay` is the engine's own and carries no version: check it at each upgrade. Without it the outbox waits
   for good.
4. Write `state.json` whole (a temporary file, then a rename), `_pass` included, one pass at a time per machine.
5. Take `--notify` out of the scheduled `brain alerts --all`, which then sends nothing, writes no state and still
   refreshes the green pull requests. The machine follows only after `brain schedule install --apply`, from your own
   terminal: until then the installed task runs as before, and two passes write the same state.
6. Run the replacement from the system's own scheduler. A `schedules:` command is always a command of `brain`:
   `my-alerter --all` would be installed as `brain my-alerter --all` and fail at each run. To keep it there, declare
   `timed --project P --task my-alerter -- my-alerter --all`, which runs it and writes how it ended to the ledger.
7. Watch its silence yourself: the dead-man knows the pass by its command, `alerts ... --notify`, and says nothing of
   another one.
