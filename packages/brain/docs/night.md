# The night queue: runbook

`brain night` (`brain.nightqueue`, wi-brain-night-queue-v1) runs the lots prepared in the evening one by one,
unattended, merges what the standing merge authorization covers, stops at the first failure or at the weekly quota's
stop, and writes a digest for the morning. v1 is bounded: **one machine, one lot at a time**. Nothing in it installs
or arms anything: the scheduled task that starts the night, and the machine kept awake, are the owner's gestures, each
planned and applied apart.

## How a session starts unattended

The desktop app starts a session only in a turn its owner typed, so the night cannot go through it. The Claude Code
CLI can:

```
claude -p PROMPT --output-format json --session-id <uuid> --permission-prompts none --name night-<id>
claude -p PROMPT --output-format json --resume <uuid> ...     # another turn of the same session
```

`-p` runs one turn headless and prints one JSON result: `is_error`, `total_cost_usd`, `session_id`, `usage` (with
`iterations`, one entry per API call: the last one's input is the session's context). `--permission-prompts none`
denies whatever would prompt: nobody answers at night.

**The login is the machine's own.** A machine whose sessions borrow the desktop app's login (a remote host the app
drives over SSH) has none: there `claude -p` answers `Not logged in · Please run /login` (`api_error:
no_credential`) at no cost. Checked on 2026-12-11 on such a host with the CLI 2.1.345: `claude auth status` gave
`loggedIn: false`, and a dry `-p` call returned that error with `total_cost_usd: 0`. The night never types, reads or
stores a key: `brain night plan` reads `claude auth status`, and the run refuses to start without a login. Logging the
machine in is the owner's gesture, in their own terminal: `claude auth login` (the subscription's login), or `claude
setup-token` (a long-lived token for unattended use). Cloud sessions (`claude --cloud`) need the same login and run
off the machine: not v1's.

## The evening: queue the lots

For each lot the day coordinator has prepared (its worktree made, its brief written by `brain brief`, no decision
open on it, no one-way door expected):

```bash
brain night add wi-x --cwd ~/code/.wt/wi-x --brief ~/.brain/briefs/wi-x.md --budget 400000
brain night add coordinator-night --kind coordinator --cwd ~/code/brain --brief ~/.brain/briefs/night.md --budget 600000
brain night list
brain night plan
```

`brain night plan` exits 1 while the run is blocked and says why: no `claude` CLI (set `night.claude` to its path), not
logged in, the weekly quota at the stop or unknown (note a reading: `brain usage quota --observe PCT --resets
RESETS_AT`), the queue empty, no lot ready (a brief or a worktree missing, a budget out of range).

## The night: the run

`brain night run --apply` runs it, from the owner's terminal or their scheduled task (never a Claude Code session's
shell: it refuses there). One run at a time: the lock `<BRAIN_HOME>/locks/night.lock`. For each ready lot, in order:

1. **The quota.** The weekly window as the usage governor reads it (the newest reading in force, the last forecast's
   pace): at `night.quota_stop` % or more (default 85, the standing ADR's stop), with no reading of the week in
   force, or with a newest reading older than 12 hours, the night stops before the lot (fail closed). It is read
   again between a lot's turns and before a successor starts. Nobody notes a reading at night, and the governor's
   pace runs past a reading for an hour at most: note one in the evening, right before the night.
2. **The session.** `claude -p` in the lot's worktree, told to read its brief, never to merge, force-push or amend,
   and, when it stops, to write its result file, `<BRAIN_HOME>/night/runs/<date>/<id>.result.json`:

   ```json
   {"v": 1, "status": "done", "prs": [{"repo": "OWNER/NAME", "number": 12}], "one_way_door": false, "note": "..."}
   ```

   `continue` gets another turn of the same session (`--resume`) while the context stays under `night.restart_at` of
   the lot's budget (0.6) and the turns under `night.max_turns` (20). The context is the last API call's tokens
   (`usage.iterations`), else the turn's whole usage (an overstatement: the threshold comes early); a result with no
   usage at all counts as past the threshold. Past the threshold:
   - a **coordinator** (`--kind coordinator`) gets one more turn to write its hand-over note,
     `<BRAIN_HOME>/night/runs/<date>/<id>.handover-<n>.md`; then a fresh session, its successor, reads the note and
     the brief and carries on, at most `night.max_restarts` times (3);
   - a **lot** stops checkpointed: the morning decides its expansion (the brief's budget steps).
3. **The merge gate**, per PR of the result. Held for the morning, whatever `night.merge` says, when its lot stopped
   checkpointed (unfinished work), when it is a draft or not open, when gh lists 100 files or more (the list may be
   cut), or when it is a one-way door (the lot says so; it touches a `contracts.lock/`, a `schemas/` or
   `*.schema.json` file, a licence, `pyproject.toml`, `migrations.py`, or a `night.hold` glob; its title or branch
   says release, version, bump, pin or tag, or a version number; its body has a `Contract:` or `One-way door:` line).
   Held too when `night.merge` is off (the default), and when the machine's ship queue holds another open PR:
   `brain ship --run` takes every queued entry, and the night merges only what it gated itself. Else `brain ship PR
   --slug OWNER/NAME` queues it and `brain ship --run` merges it under its own gate (the review stamp with no finding
   left open, every CI check green at the head merged, the public check's stamp, `merge.merger`). A PR the gate
   refuses, or one a red base keeps waiting, is held with its reason.

**The stops.** The first failure stops the night, the lots after it left in the queue: a session's error (`is_error`,
an exit code other than 0, no JSON result), a turn past `night.lot_timeout_minutes` (240: the session's whole process
tree is stopped, its tools included), a turn that wrote no result file or `failed`, a coordinator's hand-over note not
written in that turn (a note left by an earlier run is removed first), a merge the merger did not do (failed, culprit,
stopped, crashed, past its bound, no report). The quota stops it too, before a lot, between turns, before a successor.
A checkpoint is no failure: the night goes on with the next lot.

**What survives a crash.** A lot that ran to its end (done or checkpointed) leaves the queue at once, before its PRs
are gated, so a lot that pushed never runs twice. The digest is written after each lot and once more at the end,
whatever ends the run: an exception or a signal writes it with the stop `crash`, then the error goes on.

## The morning: the digest

```bash
brain night digest              # the newest
brain night digest --date 2026-12-12 --json
```

`<BRAIN_HOME>/night/digest-<date>.json` (`v` 1) and its Markdown beside it (a second run the same day writes over
them): when it ran and on which machine, the quota at its start and end, why it stopped (`failure`, `quota`, `blocked`,
`crash`, or none), then **Merged**, **Waiting on the owner** (the PRs held with their reason,
the lots checkpointed), **Failed**, and each lot's state, turns, restarts and cost. A lot that ran (done or
checkpointed) left the queue; one that failed or was never reached is still in it: fix it, or `brain night remove`
it.

## The settings

config.json `night`, owner-only (`brain config set` refuses it; [formats.md](formats.md) and
`schemas/config.schema.json` describe each key):

| Key | Default | What it does |
|---|---|---|
| `claude` | `claude` on the PATH | the CLI the night runs |
| `merge` | `false` | `true`: PRs that are no one-way door go through `brain ship` |
| `quota_stop` | `85` | the weekly percent from which no lot and no turn starts |
| `restart_at` | `0.6` | the share of a lot's budget past which it gets no further turn |
| `max_restarts` | `3` | a coordinator's successors in one night |
| `max_turns` | `20` | a lot's turns in one night |
| `lot_timeout_minutes` | `240` | the bound of one turn, and of the merger's run for a lot's PRs |
| `permission_mode` | none | the sessions' `--permission-mode` |
| `hold` | `[]` | more globs that hold a PR as a one-way door |

## The test phase

The first nights are a test phase (wi-brain-night-test-phase): the scheduled task that runs `brain night run --apply`
is planned and applied by the owner (`brain schedule install`, a plan then `--apply`), the machine is kept on and
awake, and each morning the owner reads the digest and validates the night's work. Keep `night.merge` off for the
first night to read what it would have merged.
