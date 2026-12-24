# Alerts: replacing a part of them by another tool

What another alerting tool must read and answer to take the place of the Brain's (`brain.alerts`). What each source
watches is said at the head of `alerts.py`; the pass and its schedule, in the package README (« Schedules and the
alerts pass »).

The Brain's alerting is three jobs, joined by two formats. Each job is replaced alone:

| Job | Today | Joined to the next by |
|---|---|---|
| **detect**: find what is wrong | the sources of `brain alerts` | the alert event (format 1) |
| **hold**: say what is open now | `brain alerts`, `brain status`, the cockpit | `brain alerts --json` (format 2) |
| **send**: tell a person, once | `brain alerts --notify`, through `brain notify` | nothing: the end |

## Format 1: the alert event, what a detector writes

One JSON object per line, the contract `event`, `v` 1 (`schemas/event.schema.json`, `kind: alert`):

<!-- example: event -->
```json
{"v": 1, "kind": "alert", "at": "2026-11-02T03:00:00Z", "host": "host-a", "project": "demo", "task": "nightly-export", "key": "export:nightly", "severity": "error", "state": "open", "source": "my-monitor", "message": "no file since 26 h"}
```

- **Where**: `brain alerts raise KEY MESSAGE --level L` and `brain alerts resolve KEY` write it, or the tool appends to
  a `.jsonl` file that the project names under `alerts: events:` (a file, or a folder read with its subfolders). A tool
  never writes into `$BRAIN_HOME/ledger/` itself: the command takes that ledger's lock.
- **`project`** is a project's name in the registry. A line of another project, or without `at`, is skipped silently.
- **`key`** names the alert for its whole life, without a space. The last event of a key, by `at`, decides: `state:
  open` keeps it open, `resolved` closes it. An open alert does not expire while its file is read, so a detector must
  write the `resolved`.
- **`severity`** is `info`, `warn`, `error` or `critical`.
- The ledger is read for this month and the one before; a declared file is read whole, at each read. An alert still
  open after that is raised again by its detector.

To detect with another tool only, declare its file and leave the project's other `alerts:` keys out. The sources that
need no declaration (watched stacks, main checkouts, idle branches, the engine's own errors) stay: a project can lower
their level (`alerts: levels:`), it cannot turn them off.

## Format 2: the open alerts, what a sender or a view reads

`brain alerts --all --json` prints one document:

| Key | What it holds |
|---|---|
| `quick` | `true` when only the files and events were read (`--quick`) |
| `projects[]` | one per project: `project`, `found` (`false`: not on this machine, nothing else follows) |
| `projects[].error` | the project's `alerts:` is malformed: its alerts are **unknown**, not absent |
| `projects[].open`, `counts` | how many are open, and by level |
| `projects[].alerts[]` | `project`, `key`, `level`, `source`, `subject`, `message`, and when known `since` and `code` |
| `projects[].last_pass` | when the Brain's own pass last recorded this project, or null |
| `projects[].pass` | only on the project that declares the pass: the watch on it (`silent`, `line`...) |

`--fail-on LEVEL` exits 1 when one is open at that level or above.

What a sender must do with it, as the Brain's pass does:

1. **Run it without `--quick`**, at its own pace. That read is also what runs this machine's dependency probes and
   asks about the waiting pull requests; `--quick`, `brain status` and the cockpit only show their last run.
2. **Keep its own memory** of what it sent, by `project` and `key`, outside `$BRAIN_HOME/alerts/`. Send a new key, a
   level that rose, and a send that failed. A message that changes at the same level is not sent again.
3. **Send `resolved` once** when a key it delivered is gone, but never for a project with `error` or `found: false`,
   nor from a `--quick` read: there, a missing key means « not read ».
4. **Keep quiet when asked**: the Brain holds what is below `critical` during a project's quiet hours. A sender that
   calls `brain notify send --project P --level L --key KEY MESSAGE` keeps the routes, the quiet hours and the
   throttle; one with its own channels answers for them itself.

## Turning the Brain's sender off

Remove the `alerts --all --notify` schedule from the registry, then `brain schedule install --apply` (the owner's
gesture). Two senders at once tell everything twice.

What stops with it, since the pass also does it:

- **the watch on the pass itself**: the « silent » line reads the Brain's own pass only. The new sender needs its own
  dead man's switch, since a silent sender cannot say that it is silent;
- **the outbox**: a message that `brain notify send` could not deliver waits for `brain alerts --notify` to retry it;
- **the summary after quiet hours**, and the regular measure of stale worktrees (`brain tidy`).

`$BRAIN_HOME/alerts/state.json` (contract `state-alerts`, `v` 1) and its history `alert-<yyyy-mm>.jsonl` are the Brain
sender's own memory. **They are not an interface**: do not read or write them. Left behind, the old state still gives
`last_pass` its last date, and keeps the alerts that a slow probe could not read again.

## What is not replaceable this way

The cockpit, `brain status` and a session's start compute the open alerts themselves, by the same code: they do not
ask another tool. One that must be seen there writes format 1. `brain serve` has no alerts endpoint yet.

## What holds this page

The example above is read by a test through `brain alerts`, and the keys of format 2 are compared with this table
(`tests/test_alerts.py`). A changed key of the event is a changed contract (`contracts.lock/event.json`). The keys of
`brain alerts --json` have no schema of their own: the command's help calls them stable, and that test holds this table.
