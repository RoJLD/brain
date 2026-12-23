# The alerts: what another alerting tool must read and answer

(The code is `brain/alerts.py`, its settings the `alerts:` of a project in `projects.yaml`.)

`brain alerts` gathers each project's open alerts, and `brain alerts --all --notify`, run by a schedule, sends what
changed since the last pass. This page is the contract around that command: what comes in, what goes out, and what the
rest of the brain reads from it. A tool that takes the same input and leaves the same files can replace it without a
change to its writers or its readers.

```text
writers ── alert events ──> [ the alerting tool ] ── state.json, history ──> brain status, the cockpit, the dead-man
                                      └── brain notify (or its own channel) ──> the owner
```

## 1. In: the alert events

Every writer (a monitor, a watchdog, `brain alerts raise | resolve`, `brain.alerts.emit`) appends one JSON object per
line, of kind `alert` of `schemas/event.schema.json` (the contract `event`, `v` 1):

```json
{"v": 1, "kind": "alert", "at": "2026-12-20T08:15:00Z", "host": "workstation", "project": "lab", "task": "nightly-copy", "key": "freshness:prices", "severity": "warn", "state": "open", "source": "watchdog", "message": "the last copy is 26 h old"}
{"v": 1, "kind": "alert", "at": "2026-12-20T09:02:00Z", "host": "workstation", "project": "lab", "task": "nightly-copy", "key": "freshness:prices", "severity": "info", "state": "resolved"}
```

| field | rule |
|---|---|
| `v`, `kind`, `at`, `host`, `task`, `key`, `severity`, `state` | required; `at` in UTC |
| `key` | the alert's stable id within the project, without a space: every event of one alert carries the same one |
| `severity` | `info`, `warn`, `error` or `critical`: the level it is sent at |
| `state` | `open` or `resolved` |
| `project` | which project it is about |
| `message`, `source`, `link`, `code`, `pid` | optional; the message is one line of 500 characters at most |

Any other key is refused by the schema. They are read from two places: `$BRAIN_HOME/ledger/alert-<yyyy-mm>.jsonl`
(the month of `at`; this month's file and the one before), and the folders or files a project names under
`alerts: events:`.

**The fold.** The last event of a key decides: `open`, it is open at that severity and with that message; `resolved`,
it is closed. Its `since` is the first `open` after the last `resolved`. An older line is never rewritten.

`brain alerts` has other sources, which it measures itself (the scheduler, the stacks, the code index, the audit, the
checkouts...). They are its own work, not this contract: a replacement chooses what it watches.

## 2. The settings

Under a project's entry of `projects.yaml`, `alerts:` holds `scheduler`, `exits`, `tasks`, `stacks`, `files`, `events`
and `levels`. The head of `brain/alerts.py` says what each does, with an example. A replacement honours `events:`
(where a project's events are) and `levels:` (a source's level instead of its default), or says that it does not.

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

- `counts` holds only the levels that have an alert; an alert may also carry a `code`.
- `{"project": ..., "found": false}`: the project's folder is not on this machine. An `error` in place of the alerts:
  they could not be read. Neither is « no alert ».
- `--notify` adds `notify`, the lines the pass printed.
- `--fail-on LEVEL`: exit 1 when an alert of that level or above is open; 0 otherwise.

This document is the engine's own and carries no version: a program that must survive an upgrade reads the events and
the state below, which do.

## 4. Out: the pass

A pass compares the open alerts with the last pass and sends:

- an alert that is new, whose level rose, or whose last send did not go (`failed`, `unset`), at its level;
- `resolved: ...` at `info` for one that closed, only when its opening was delivered.

Then it writes two things.

**`$BRAIN_HOME/alerts/state.json`** (the contract `state-alerts`, `v` 1, left unwritten; a file of a higher `v` is never
overwritten, and the pass sends nothing rather than send without a record):

```json
{"lab": {"open": {"freshness:prices": {"level": "warn", "since": "2026-12-20T08:15:00Z",
                                       "message": "the last copy is 26 h old [watchdog]", "source": "events",
                                       "subject": "nightly-copy", "sent": "delivered"}},
         "last_pass": "2026-12-20T08:30:00Z"},
 "_pass": {"at": "2026-12-20T08:30:00Z", "host": "workstation", "unset": [], "clock": {"boot": 1766200000, "awake": 5400}}}
```

- one key per project, its open alerts by key and the time of its last pass;
- `_pass`: the machine's last pass: when, where, the notification variables that were not set, and the machine's clock
  (`{}` where it cannot be read).

**`$BRAIN_HOME/alerts/alert-<yyyy-mm>.jsonl`**: the history, one event of the schema above for each change.

## 5. Who reads what

| reader | reads | without it |
|---|---|---|
| `brain schedule list`, `brain status`, the SessionStart health hook (`brain.schedule.last_pass`) | `_pass` | the dead-man says the pass is SILENT after two cadences |
| `brain status`, the cockpit (`brain.status.alerts_of`) | a project's `last_pass` and `open` | the last pass is unknown; a checkout git cannot read loses its last known alert |
| `brain migrate` (`brain.migrations`) | the file's `v` | nothing to migrate |

`brain status` and the cockpit compute the open alerts themselves, through `brain.alerts`, on each display: they do not
read a replacement's findings. For them to show there, the replacement appends them as alert events (section 1).

## 6. To replace the pass

1. Read the events of section 1 and fold them by key.
2. Send each change once, by `brain notify send` or by a channel of your own.
3. Write `state.json` whole (a temporary file, then a rename), `_pass` included, one pass at a time per machine.
4. Declare it in place of `brain alerts --all --notify`. The dead-man recognises a schedule by that command, so a
   replacement under another command keeps its own watch over its silence.
