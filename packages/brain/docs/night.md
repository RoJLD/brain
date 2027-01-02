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
denies whatever would prompt: nobody answers at night. A guard's card (a `PreToolUse` hook that answers `ask`) is denied
too, whatever `night.permission_mode` says. Checked with the real CLI, 2.1.293 on Windows, on 2026-12-25 (threat T44):
one `Write` asked of a session started with `--permission-prompts none` and such a hook was refused in the modes
`default` and `bypassPermissions` (the result's `permission_denials` names it, no file was written); without the hook,
`bypassPermissions` wrote the file. To check another version, by hand: `claude -p --permission-prompts none
--permission-mode bypassPermissions --settings FILE PROMPT`, FILE holding the hook.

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
RESETS_AT`), the queue empty, no lot ready (a brief or a worktree missing, a budget out of range, a worktree the night
cannot watch).

**One worktree a lot, on its branch, with its origin on GitHub.** Before its first session, the night reads each ready
lot's branch, commit, origin, git configuration, brief and changed, untracked or ignored files (by their content, with
what a session loads: `CLAUDE*.md`, `.mcp.json`, `.claude/`), in memory. An origin whose URL names no GitHub repo (an
SSH host's alias) is named by `gh repo view`, when that repo is on github.com. A lot on no branch, or whose origin still names no repo, does not run: which
pull requests it merges could not be asked. Nor does a lot whose brief, worktree or git configuration changed since the night began, or that
was made ready since: another lot's session may have done it. It stays queued, and the digest says why, with the
first paths or the configuration keys that changed. A normal night can meet it too: a session that changes a setting the
worktrees of one repo share (`git remote add`, `core.hooksPath`), or a program that writes to a log git ignores. So the second of
two lots on one worktree is skipped. A lot whose worktree has a submodule checked out, a file in
the folder of one that is not, or another repository (untracked, or made over tracked files) does not run: git says
nothing of their files. The whole worktree is compared, also for a lot whose folder is inside it. A file that another
program holds at one of the two readings is compared by its size and time. Inside a folder that git ignores whole (a virtual
environment, a build), nothing is compared.

## The night: the run

`brain night run --apply` runs it, from the owner's terminal or their scheduled task, never a Claude Code session: it
is an owner gesture the guard refuses to a session's tool call ([guards.md](guards.md), category `arming`), and the
command refuses itself while any session marker is set, even empty. The task that `brain schedule install` writes for it
starts at its times alone: the scheduler refuses a start on demand (`AllowStartOnDemand` false for the Task Scheduler,
`RefuseManualStart` for systemd; a crontab line has none). One run at a time: the lock
`<BRAIN_HOME>/locks/night.lock`. SIGTERM, SIGHUP and Ctrl+C stop the running session's whole tree, write the digest
with the stop `crash`, then release the lock (exit 130). Each run has an id, its start in UTC (`2026-12-12T010000Z`),
which names its folder `<BRAIN_HOME>/night/runs/<run id>/` and its digest. For each ready lot, in order:

1. **The quota.** The week's newest reading as the usage governor reads it, plus what the night's own turns cost
   since that reading (each turn's `total_cost_usd`), converted by the ledger's calibrated dollars per percent: so
   the percent moves as the night spends. At `night.quota_stop` % or more (default 85, the standing ADR's stop) the
   night stops. A reading older than 12 hours, or one without a calibrated conversion that is older than the
   governor's freshness window (60 minutes), or no reading at all, is unknown: the night stops (fail closed). It is
   read before each lot, between a lot's turns and before a successor starts. Note a reading in the evening, right
   before the night (`brain usage quota --observe`).
2. **The session.** `claude -p` in the lot's worktree, told to read its brief, never to merge, force-push or amend,
   and, when it stops, to write its result file, `<BRAIN_HOME>/night/runs/<run id>/<id>.result.json`:

   ```json
   {"v": 1, "status": "done", "prs": [{"repo": "OWNER/NAME", "number": 12}], "one_way_door": false, "note": "..."}
   ```

   `continue` gets another turn of the same session (`--resume`) while the context stays under `night.restart_at` of
   the lot's budget (0.6) and the turns under `night.max_turns` (20). The context is the last API call's tokens
   (`usage.iterations`), else the turn's whole usage (an overstatement: the threshold comes early); a result with no
   usage at all counts as past the threshold. Past the threshold:
   - a **coordinator** (`--kind coordinator`) gets one more turn to write its hand-over note,
     `<BRAIN_HOME>/night/runs/<run id>/<id>.handover-<n>.md` (that turn's result file is read too); then a fresh
     session, its successor, reads the note and the brief and carries on, at most `night.max_restarts` times (3);
   - a **lot** stops checkpointed: the morning decides its expansion (the brief's budget steps).
3. **The merge gate**, per PR of the result. Its commands run from `<BRAIN_HOME>`, and the engine's isolated from the
   folder it runs in (`python -I`), so that no file of the lot stands in for the engine's. (`-I` leaves out
   a `pip install --user`: such an install holds every PR, « No module named brain ».) Only a PR the lot made is
   gated: its repo must be the worktree's `origin` and its branch the one the worktree was on, both as they were before the
   night's first session (queue the lot with its worktree on its branch), never a fork's; its head must be a commit of that branch
   made since then; any other is held ("not the lot's"). A PR the lot
   merged itself, against its brief, is flagged in the digest with its one-way-door check, and a door found there
   stops the night. Held for the morning, whatever `night.merge` says, when its repo is not in `night.repos` (the
   repos the standing authorization covers without conditions the night cannot check; none by default), when its lot
   stopped checkpointed (unfinished work), when it is a draft or not open, when gh lists 100 files or more (the list may be
   cut), or when it is a one-way door (the lot says so; it touches a `contracts.lock/`, a `schemas/` or
   `*.schema.json` file, a licence, `pyproject.toml`, `migrations.py`, or a `night.hold` glob; its title or branch
   says release, version, bump, pin or tag, or a version number; its body has a `Contract:` or `One-way door:` line).
   Held too when `night.merge` is off (the default), and on a machine that config.json does not declare the merger of
   the PR's repo (`merge.repos.<owner/name>.merger`, else `merge.merger`): with none declared, the night merges nothing,
   where a day's `brain ship` still merges on any machine. Else that PR alone is merged, never through `brain ship --run`
   (it would take the queue's other entries and, on the merger, every repo's ship requests): `brain merge-ready PR --slug OWNER/NAME` gates it (open, fresh, nothing of
   main lost, every CI check green at the head, the review stamp with no finding left open but a low filed as an item, the public check's
   stamp), then `gh pr merge --match-head-commit <head>` merges that head with the repo's allowed method, and the PR
   is read back. A PR the gate refuses, or whose head moved during the gate, is held with its reason; a merge that
   did not land is a failure.

   A PR the result lists that is merged already is checked first, whatever branch the worktree is on now: when its
   head commit is in the lot's worktree, the lot merged it itself; a one-way door there, or a file list of 100 (gh
   may have cut it), stops the night. One that someone else merged from another branch, or while the gate ran, is
   listed apart, never as the night's.

   Then, however the lot ended (done, failed, stopped, crashed), GitHub is asked about the pull requests of its branch
   (`gh pr list --head BRANCH --state all`), then about those of every lot that ran before it. The first question left
   without an answer ends them, and the stop names the lots not asked again. These are in the digest and stop the night: one merged since the night began that the lot's result does not name,
   or that is a one-way door; one merged after the gate held it; an open one whose auto-merge is armed (GitHub would merge
   it later); no answer. A merge from the lot's own branch is laid on the lot under « Merged by a lot itself », whoever
   made it: GitHub shows the account, which is the same. After a night that was killed outright, the next one asks since
   that night's start, and a merge from before its own is said so. Not seen: a merge from another branch, unless the result names it, and one that lands once the
   night has ended (threat T45).

**The stops.** The first failure stops the night, the lots after it left in the queue: a session's error (`is_error`,
an exit code other than 0, no JSON result), a turn past `night.lot_timeout_minutes` (240: the session's whole process
tree is stopped, its tools included), a turn that wrote no result file or `failed`, a coordinator's hand-over note not
written in that turn (a note left by an earlier run is removed first), a merge the merger did not do (failed, culprit,
stopped, crashed, past its bound, no report). The quota stops it too, before a lot, between turns, before a successor.
A checkpoint is no failure: the night goes on with the next lot.

**What survives a crash.** A lot that ran to its end (done or checkpointed) leaves the queue at once, before its PRs
are gated, so a lot that pushed never runs twice. The digest is written after each lot and once more at the end,
whatever ends the run: an exception or a signal writes it with the stop `crash`, then the error goes on. `brain night`
killed outright (the task's time limit, `Stop-ScheduledTask`, `kill -9`) has no time to stop anything itself. On Windows
the system ends the running turn with it, its tools included, and a stack the lot brought up during that turn too:
bring it up again in the morning. It also ends an engine's own job that a turn left running (the memory's sync) and a
command of the merge gate in flight. Not ended there: what a scheduled task or WMI started for the session, and a session
whose job object could not be made. On Linux and macOS the running session and its tools may run on: look for them
before another night.

## The morning: the digest

```bash
brain night digest              # the newest
brain night digest --date 2026-12-12 --json
```

`<BRAIN_HOME>/night/digest-<run id>.json` (`v` 1) and its Markdown beside it (`--date` reads the newest run that
started that UTC day), every line through the secret patterns first: when it ran and on which machine, the quota at
its start and end, why it stopped (`failure`, `quota`, `blocked`, `crash`, or none), then **Merged**, **Merged by a
lot itself** (when any), **Merged by someone else** (when any), **Waiting on the owner** (the PRs held with their reason, the PRs of a lot that failed,
stopped or crashed, never gated, the lots checkpointed or stopped), **Failed** (a crashed lot in flight included),
and each lot's state, turns, restarts and cost. A lot that ran (done or
checkpointed) left the queue; one that failed or was never reached is still in it: fix it, or `brain night remove`
it.

## The settings

config.json `night`, owner-only (`brain config set` refuses it; [formats.md](formats.md) and
`schemas/config.schema.json` describe each key):

| Key | Default | What it does |
|---|---|---|
| `claude` | `claude` on the PATH | the CLI the night runs |
| `merge` | `false` | `true`: the lot's PRs that are no one-way door are merged one by one after `brain merge-ready` |
| `quota_stop` | `85` | the weekly percent from which no lot and no turn starts |
| `restart_at` | `0.6` | the share of a lot's budget past which it gets no further turn |
| `max_restarts` | `3` | a coordinator's successors in one night |
| `max_turns` | `20` | a lot's turns in one night |
| `lot_timeout_minutes` | `240` | the bound of one turn, and of the merger's run for a lot's PRs |
| `permission_mode` | none | the sessions' `--permission-mode` |
| `hold` | `[]` | more globs that hold a PR as a one-way door |
| `repos` | `[]` | the repos (`OWNER/NAME`) the night may merge in; any other PR is held |

`run_modes.night.quota_stop` and `run_modes.night.handover_at` (README « Run modes »), when set, replace
`quota_stop` and `restart_at`: `brain modes show night` says which one the night runs on.

## The test phase

The first nights are a test phase (wi-brain-night-test-phase): the scheduled task that runs `brain night run --apply`
is planned and applied by the owner (`brain schedule install`, a plan then `--apply`), the machine is kept on and
awake, and each morning the owner reads the digest and validates the night's work. Keep `night.merge` off for the
first night to read what it would have merged.
