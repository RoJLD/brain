# The lifecycle contract of a brick: six verbs, three exit codes, one report

(`wi-brain-lifecycle-report-format`; the code is `brain/lifecycle.py`, the schema
`brain/schemas/lifecycle-report.schema.json`, the contract `lifecycle-report` of `brain contracts`.)

A **brick** is anything installed on a machine that has a version: the engine, an application of the hub, a set of
plugins. Each installs, updates and removes itself its own way. This page is what they share: the names of the verbs,
what their exit codes mean, and the one JSON document a run prints, so that a driver, an alert or a rollout reads every
brick alike. There is no installer of everything here.

## The verbs

| Verb | Changes the machine | What it does |
|---|---|---|
| `status` | no | the version installed, the one this machine should run, how far behind, the last verify; bounded in time, works offline |
| `install` | yes | from nothing to running |
| `update` | yes | from the version installed to the desired one; never across a minor version without the owner |
| `verify` | no | the brick's own checks after a change |
| `rollback` | yes | back to the version before, the data kept |
| `uninstall` | yes | removes the code; the data and the configuration stay unless their purge is asked |

- A verb that changes the machine **plans by default**: it says what it would do and does nothing. The apply is another
  invocation.
- A verb a brick does not offer is not declared, and its driver says « not offered ». It never guesses.

## The exit codes

| Code | Meaning | In the report |
|---|---|---|
| 0 | done, or nothing to do | `ok: true`; with `partial: true` when a step was left out |
| 1 | failed | `ok: false`, the failed step's `ok: false` and its `why`; `rolled_back` says whether the version before is back |
| 2 | refused by a gate, nothing changed | `ok: false` and `refused`, the gate in words |

A command line the program does not know also exits 2 (argparse's), without a document: no report on stdout means the
verb did not start.

## The report

Asked for JSON, a run prints one `lifecycle.report/v1` document as its last and only output on stdout; its progress, if
any, goes to stderr.

```json
{
  "v": 1,
  "brick": "brain", "verb": "verify", "mode": null,
  "machine": "workshop", "ring": null,
  "from": "0.13.0", "to": "0.13.0", "desired": "0.13.0",
  "ok": true, "partial": true, "refused": null,
  "steps": [
    {"name": "version", "ok": true, "rc": 0, "why": "", "log": "/srv/brain/release/version.log"},
    {"name": "tests", "ok": null, "rc": null, "why": "--no-tests", "log": null}
  ],
  "rolled_back": false,
  "started": "2026-12-16T09:00:00Z", "finished": "2026-12-16T09:00:07Z"
}
```

Every key is always there, `null` when there is nothing to say.

| Key | What it says |
|---|---|
| `v` | the format's version, 1 |
| `brick`, `verb` | the brick's id in the catalogue that declares it (the engine's: `brain`), and one of the six verbs |
| `mode` | `plan` or `apply`; `null` for `status` and `verify`, which change nothing |
| `machine`, `ring` | the machine's name (`$BRAIN_MACHINE`, else the host name) and its rollout ring, `null` when none is declared |
| `from`, `to` | the version installed when the run started, and when it ended (in a plan: the one an apply would install) |
| `desired` | the version this machine should run; for the engine, the pin. `from`, `to` and `desired` are spelled alike (`0.13.0`, never `v0.13.0` beside it): compare them as they are |
| `ok` | no step failed and nothing refused the run |
| `partial` | the run is `ok` and left out a step it covers. Always `false` in a plan, a failure or a refusal |
| `refused` | the gate that refused the run, in words; else `null` |
| `steps[]` | in order: `name`; `ok`; `rc`, its process's exit code or `null`; `why`, the reason, or `""`; `log`, its output's file on that machine, or `null` |
| `rolled_back` | the run failed and put the version it started from back |
| `started`, `finished` | UTC, to the second |

### A step that did not run

Its `ok` is `null`, never `true` nor `false`, and its `why` is required: a tool that is missing, the flag that skipped
it, the step before it that failed, or, in a plan, what the apply will do. Three things follow:

- **Never read `null` as passed.** A reader that tests `ok` for truth counts it as not passed, which is the safe side.
- A run that passed without that step is `ok: true, partial: true`, exit 0: nothing is broken, and the proof is not
  whole. Whether a partial verify is enough is the reader's choice: a driver may accept it, a rollout gate may not.
- `partial` and the steps never disagree: `brain.lifecycle.report` computes `ok` and `partial` from the steps.

### Reading one

- A key you do not know is a newer writer's: ignore it, keep it if you store the document. An additive key keeps `v`.
- A `v` higher than the one you know: refuse it by name (`lifecycle.report/v2 is newer than this engine, which reads
  lifecycle.report/v1`), and read nothing else of it. A new verb, a new mode, a rename, a removal or a new meaning is a
  higher `v`.
- `brain.lifecycle.read` does both for the engine, and refuses a document that breaks the schema. A program in another
  language reads the schema file; `tests/fixtures/formats/lifecycle-report/v1/` holds two documents to test against.

### On a machine's branch

A machine keeps the reports of its bricks on its own branch of the seat stream (`machines/<machine>`, messages.md),
beside its streams: `reports/<brick>.jsonl`, append-only, one report per line, the newest last. The code is
`brain/stream.py`. The engine's own status is written by `brain msg fetch`, once `config.json` declares
`coordination.stream`, and shown by `brain status --machines` (messages.md, « Each machine's version »); no command
writes or shows another brick's yet.

- `brain.stream.put_report(store, report)` appends one. The report's `machine` is the store's, or it is refused: a
  branch holds its own machine's reports and no other. A report that says what the brick's last one said, its times
  aside, is not written again before a day has passed since that one, so the branch grows with what changes, plus one
  line a day that says the machine still reports. After a last one dated in the future, it is written at once.
- `brain.stream.reports(store)` gives the newest report of each brick of each machine, this one's and, after a fetch,
  the others'. A line that is no report this engine reads (not JSON, a higher `v`, a document that breaks the schema)
  is named in `unread` and never taken for one. A report whose `machine` is not its branch's, or whose `brick` is not
  its file's, is named in `refused`: only a machine writes its branch, so the branch says whose report it is.
- A report whose `finished` is more than an hour ahead of the reader's clock is never the newest: a wrong clock wrote
  it, or reads it, and it would hide every later one until that date. `unread` says once per machine and brick how many
  there are.
- How old a machine's word is: the `finished` of its newest report. A machine that is silent has no new line; nothing
  here says it is off.

## The engine's verbs

The engine is the brick `brain`. `brain release verify --json` is its first report: the checks are the steps (those
left out with `ok: null`), the pin is `desired` ([release.md](../../../docs/release.md), « Where a release stands »).
Without a planning brain to judge against, it is refused (exit 2). `--no-tests` takes seconds and is partial; without
it the brain's own tests run too, for minutes.

The machine's last verify stays in `$BRAIN_HOME/release/verified.json`, the engine's own record and not this document:
`brain release status` reads it, and says when it is stale.

`brain launch --json` is the second: the brick is `machine`, the verb `install` (a plan, or `--apply`), and each step
carries `state`, `who` and `commands` beside the format's keys ([launch.md](launch.md), « Stage 2 »).

A status of the engine, without a step, is what each machine publishes on its branch (above).

Nothing else emits the report yet: the verbs `status`, `update` and `rollback` of the engine, the applications of the hub and the
log of the runs on a machine come with their own items.
