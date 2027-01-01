# Changelog — brain

The command shares the repo's tag series with `research-graph`: `vX.Y.Z` is both at X.Y.Z.

## 0.14.0 — 2026-12-29 — wave s19: guards that miss less and answer in time, safer nights, big files sealed out of git (brain blob), Claude projects read and resumed (brain cloud)

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` (not pushed) and runs `brain sync`. A brain whose `config.json`
   declares `engine.installer`: merge the PR that moves `engine.pin`, then `brain release apply` instead. Do it on every
   machine, and in the brain's CI, before you write any of the new keys (« The new keys », below).
2. **Restart the Claude Code sessions**, and `brain tui`, so that they run this engine and the hooks `brain sync`
   rendered: a session already open sends no Monitor call to the guards.
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`); by hand,
   `brain check --public --history` in any checkout, worktree or branch they did not stamp, before its next push.
4. **Lock the floor again**, on each machine that has a floor lock (`brain floor status` says so; the others have
   nothing to do): `brain floor lock` prints the command line to run as an administrator. A locked machine runs the
   guard's copy made by its last lock, so until then it keeps the old guard: none of the fixes below, and the Monitor
   tool's commands unread.

**What else newly refuses, by default**, and needs nothing beforehand:
- a session's `claude` command that would start a session with fewer guards than its own: the permissions skipped, a
  wider permission mode than your default, or the hooks dropped. A plain `claude -p` passes;
- a command of the Monitor tool that the guards would refuse in a Bash call;
- a session's write to the proofs the guards and the merge gate read in `<BRAIN_HOME>` (`public-check/`,
  `reviews/stamps/`, `merge-ready/`, and what a guard reads as an answer in `cache/`);
- while `config.json` cannot be read, an outbound call that carries what the egress guard stops, on a brain that never
  turned that guard on too: repair the file, the message names the line;
- a commit, for what an ignored file staged by `git add -f` in the same call holds;
- in a public repo, a line that copies a node of the private scope tree or registry, and a pull request's title or body
  that holds a private ADR's title or id;
- with `public.message_guard` on, a text sent by `gh` to a public repo that holds a passage of a private repo of this
  machine;
- a night merges nothing where no merger is declared (`merge.merger`, or the repo's `merge.repos` entry), and holds a
  pull request whose branch is not the queued worktree's.

**What else changes by itself**: a guard out of time answers at 24 s at the latest, and a `guards.deadlines` value above
is held at 24. `brain night run --apply` exits 0 when an empty queue alone keeps it from starting; `brain release pin`
exits 1 when a step fails, and 2 on the default branch. `brain sync` marks `superseded` the decisions a later one
reverses, the old ones included. A new decision record's id carries its project. If a schedule runs
`brain night run --apply`, `brain schedule install --apply` updates its task, so that it no longer starts on demand.

**The new keys**, all optional, each to be written only once every machine and the brain's CI run this release, since an
older engine reports an error on them: `storage.remotes` and `storage` in an entry of `classes.stores` (`brain blob`),
`coordination.courier` (`brain msg`, `brain cloud`), `public.published_from` (the public check).

**The formats ask nothing**: `config.json` gains optional keys, and the pointer and the index of `brain blob` and the
data of a shift (`brain shift check`) are new.
Nothing to run for the rest.

### Added

- **`brain update --to vX.Y.Z`: back to a version this machine kept.** Each update keeps the versions before it in
  their own slots, but going back to one took a Python call by hand. The option prints its plan, then on the owner's
  yes switches to that version with no download, and moves `engine.pin` with it as an update does. The version is first
  asked whether it reads this brain and this machine's files: when a newer format says no, nothing changes and the plan
  names the file. `brain update --check` lists the versions kept. As `brain update`, it never runs from a Claude Code
  session.
- `brain blob` keeps big files (videos, books, datasets) out of git: `put` scans a file, seals it through `brain vault`
  and sends it to a folder on another disk, git holds a small pointer, `get` brings the file back checked by its sha256
  (the owner's own terminal only), `send`, `status`, `verify` and `free` look after the copies. A store takes part by the
  new `storage` key of its `classes.stores` entry, with the place named in `storage.remotes`; `brain check` reads each
  pointer against the copies it can see ([docs/blob.md](docs/blob.md); `wi-brain-blob-store`).
- `brain vault` waits longer for age and gpg on a big file: five minutes, plus one second per 5 MB.
- `brain cloud`: the Claude projects whose threads keep notes on the courier's branch (`config.json` `coordination.courier.projects`).
  `brain cloud close NAME` gives the sentence to paste in a project's chat, then says « ready to close » once the project
  itself checked that nothing is missing and no page changed since; `brain cloud resume NAME` gives the sentence to paste in a new
  project, on any account. It writes nothing ([docs/cloud.md](docs/cloud.md); `wi-brain-claude-projects-sync`).
- A decision record whose title starts with a short label (`GE-3 : ...`) answers to it: `brain sync` writes it as its
  node's alias, so `brain item show GE-3` finds it. A label several records share, or that another node answers to, is
  left out, and `brain sync` names the shared ones (`wi-brain-ddr-label-aliases`).
- A store's plan reads the repos of the projects it hosts (`backlog:` in the registry): `brain wave plan`,
  `propose` and `brain next` (`--all` too) count done what merged there, `brain wave close-merged` closes it, the files hot by history and `brain
  collisions` read them too. No new key: a hosted repo, whose tags are its own versions if it has any, is
  read from the day the wave before was reached (`props.reached`), and the range says so; without that day it is
  not read, and said (`--since` gives a start). `close-merged --write` is then refused, as it is while a hosted project's
  repo is not on this machine: `--repo` names the repos to read (`wi-brain-hosted-repos-overlay`).
- `brain release pin vX.Y.Z --write` runs the whole mechanical part of a pin PR: after the pin, it sets the features'
  statuses from the release's changelog (`have` once every item that delivers the feature is done and named by the
  changelog up to the tag, `partial` while one is left, never lowered; what is named and not moved is listed with why,
  one already `have` aside), writes the skeletons of the pin's ADR and journal entry, their judgement left TODO, then
  runs `brain sync`, which renders the plugins, the agents' files, the views and the reference. Each step is
  idempotent: a run that stopped says where, and the same command resumes there. Run it with the tag's engine, the only
  one `brain sync` accepts. It now exits 1 when a step fails, and 2 on the default branch even when the pin is there
  already (it did nothing and exited 0), or in a branch cut before the default one got the pin. `--json` gains `base`
  and `steps` (`brain.pinpass`, docs/release.md « 4. The pin and the machines », `wi-brain-pin-pr-one-pass`).
- `brain msg` reads the messages Claude projects in the cloud leave on a branch of the planning repo's remote (`config.json`
  `coordination.courier`, off until declared): `inbox`, `list`, `read`, `thread` and the owner's queue show them marked
  « not signed », screened like any other; they take no signed message's id, move no state and never reach the
  SessionStart notice ([docs/messages.md](docs/messages.md#the-courier); `wi-brain-projects-courier`).
- `brain msg send --to project:NAME` and `brain msg reply` to a project's message leave a file on that branch, in clear and
  not signed; `brain msg projects` lists the projects known (`wi-brain-projects-courier`).
- The engine's tests: each state file of `$BRAIN_HOME` that `brain migrate` covers (17) has a frozen fixture of every
  version it had, as a released engine wrote it (`installer/freeze_state.py`, run by v0.2.4 and v0.13.0), read, written
  over without a loss and held when its `v` is higher (`wi-brain-state-formats-fixtures`).
- `brain tidy` also lists what an earlier removal left, and `--apply` clears it: the worktree folders git no longer knows,
  once nothing was written in them for 24 h and they hold no file, or only files that one merged commit has at the same
  path with the same content, or ignores while a command rebuilds them and no merged commit ever tracked them (any other file keeps the folder and is named); and a repository's loose objects, from 1,000,
  packed by `git maintenance run --task=loose-objects`, which drops nothing. On Windows a worktree that a process
  holds is kept whole and the holder named when Windows tells it, where git deleted its record and half its files; and the
  temp folders of Claude Code's sessions are swept there too, once the desktop app says the session is archived, or
  when they hold no file (`wi-brain-tidy-residues`).
- `brain project add NAME --tracked [--repo DIR]...` registers a project whose backlog, journal and decisions live
  in the brain that registers it, while its code lives in a repo of its own: `--apply` writes `projects/NAME/` there
  (a new graph store, `decisions.md`, `journal.md`, never over a file), then the entry (`root: .`, its store,
  journal and decision log, each `--repo` under `repos`). The code repo holds none of them, so it can be opened
  without a second copy (`wi-brain-tracking-in-brain`).
- `public.published_from`, a list of public repos in `config.json`: a passage of a private repo that the default branch
  of one of them already holds is no longer a `copied` finding of `brain check --public --history`, so a new public
  repo made from a public template can make its first push. The template must be in `public.repos` and checked out on
  this machine; it is read at its own remote's default branch as last fetched. Every other check is unchanged, and a
  config without the key keeps its stamps. An older engine refuses the key in `brain config --check`: add it once
  every machine runs this version.
- `brain shift check FILE...`: a shift's sheet and its data say the same thing. A shift, a planned series of gestures a
  person plays from a sheet, carries its steps, durations, stops, forbidden hours, what it touches and what must hold
  before it as data (the format `shift`, v 1): the sheet's front matter, or a file beside a sheet already frozen. The
  check refuses a step with no heading, a block with no step, a hash that is not the file's, and a condition that is
  a command. It reads only, and plays nothing (`docs/shift.md`).
- `brain item move ID... --to PROJECT [--prop KEY[=TEXT]]... [--to-store STORE] [--write] [--json]` moves work
  items, specs or milestones from a store to another registered project's, ids and keys kept: a plan first, nothing
  written without `--write`. An edge whose source moves goes with it, an edge from a node that stays is left and
  names the other store's node, a generated edge is left to `brain sync`; a node in its own file arrives in its own
  file, text kept. Everything is refused before a write (an unknown or generated node, an id or an alias the other
  store answers to, a type, a status or an edge its schema lacks), and a run cut midway is resumed by the same
  command (`wi-brain-item-move`).

### Fixes

- `brain alerts --all` reads the transcripts once a pass. The hooks killed at their timeout were looked for again in
  every transcript of the last day for each project that carries the engine's alerts, so a pass over several such
  projects listed and read the same files as many times. The first project that asks now reads them and the others
  get the same answer; what could not be read is still said to each of them, and nothing is kept from one pass to
  the next. The alerts are the same.
- On Windows, the tasks the engine starts detached (the memory sync, the compiled rules, the claims, the messages' fetch)
  no longer open a terminal window each. The compiled rules' task also outlives a session whose job object ends its
  processes on close, where that job lets a process break away, as the memory sync did.
- The floor reads the paths of an ACL, owner or mode command by the program's own option style.
- `brain forecast --scope`: a project with fewer than three finished items of its own takes its estimates from the
  scope's finished items, so a young project's items are dated instead of « no estimate »; their `basis` reads
  `scope:<basis>`. A project with a history of its own keeps its own estimates.
- The engine's tests: the invented account that `test_nightqueue.py` puts in a git key is marked as one, so
  `brain check --public` passes on a checkout of the engine again.
- The engine's tests: those of the cockpit's column chooser and palette (`test_tui_palette.py`) wait for the state they
  check, 15 seconds at most, instead of a fixed pause that a slow runner outlasts.
- The engine's tests: `test_queue_work.py` compares the resume packs of two runs at one fixed time, where a minute that
  passed between them failed it.
- `brain uninstall` names the engine's clone the install guide makes (`~/brain`), which it leaves on the disk, with the
  command that removes it. It never removes it: it may be a checkout you work in.
- `brain adr new --reverses` is followed by the node: at the next `brain sync`, the decision it replaces is no longer
  `active` but `superseded` (`retired` in a store whose schema has only that word), the ones reversed before included
  (`wi-brain-adr-reverses-status`).
- `brain serve`: `/v1/queue` leaves out, subject included, a message to the owner that names an item of the personal
  sphere, whatever project it was filed under; a project whose class floor is no class (mistyped, empty, or a later
  engine's) is treated as confidential by every read that hides the personal sphere (`wi-brain-api-sphere-text`).
- The engine's tests: eight tests of `test_branches.py` and `test_handoverclaim.py` no longer fail when a run crosses
  midnight UTC; the day is fixed for each file's tests. The engine itself was right: a hand-over note written again
  after midnight is a second file, and the note already taken still allows no second successor
  (`wi-brain-branches-tests-midnight`).
- A question of the question tool whose recommended option carries its mark in the description (« (Recommandé) ... »)
  keeps its recommendation in the record (`wi-brain-capture-empty-recommendation`).
- A claim already gone from the remote (released on its merge, or broken) is dropped without an error by the Stop hook's
  renewal and by `brain claim ITEM --release` (`wi-brain-claims-gone-quiet`).
- `brain night run --apply` ends with exit 0 when an empty queue alone keeps it from starting: no alert for an evening
  without a lot (`wi-brain-night-task-fit`). `brain lot check` no longer prints the command that removes a worktree the
  night's queue names (`wi-brain-lotcheck-queued-worktree`).
- `brain seat set` never prints back an account's id or an e-mail address typed by mistake, and refuses one given as a
  harness, a provider or a plan (`wi-brain-seat-set-echoes-id`).
- `brain sync` links a decision record without `links` to the ADR, item, spec or milestone its `applied.in` names (what
  `brain record ddr --applied` writes) (`wi-brain-ddr-applied-in-edges`).
- `brain decision ask` and `brain record ddr --title` give a record an id that carries its project
  (`ddr-<date>-<project>-<title>`), as `brain queue add` does: two projects asking the same title on one day no longer
  collide. `--slug` is taken as given, and the ids already written stay (`wi-brain-decision-ddr-id-scope`).
- `brain docs check` and the reference's public check name the file that holds a refused line (`README.md:12`), no
  longer `FEATURES.md` (`wi-brain-docs-pilot-engine-gaps`).
- The check `screen.drawing` of `brain audit`: a screen sheet nested too deep for the parser is said, where it ended
  the audit in a traceback; a picture kept in Git LFS is judged by the hash its pointer names, where it read as not the
  one hashed; a picture or a drawn file over 32 MiB, and a sheet over 1,048,576 characters, are said and not judged
  (`wi-brain-drawings-review-lows`; docs/tests-graph.md).
- The egress guard no longer turns itself off without a word when `config.json` cannot be read (a trailing comma is
  enough). Until the file is repaired, an outbound call that carries what the guard stops (a secret, a private id, a
  passage of the notes, a private file) is refused, never shown as a card, and the message names the file, the line of
  the error and the repair; the others pass, so the web keeps working. `guards.egress.allow` and `local` cannot be read
  then: a call there is judged as if they were empty. A brain that never turned the guard on gets the same refusal in
  its shell calls, since such a file does not say; `"on": false`, or no key, in a file that reads stays off. A render
  (`brain sync`) made while the file is broken keeps the guard's hook (`wi-brain-egress-broken-config`).
- `brain forecast --scope <node>` names each project the brain loads in the scope and did not simulate, with why: its
  folder is not on this machine, no graph store, or a hosted project (its items are read only as its host's). They are
  in the text, on stderr with `--critical`, and first in `joint.left_out` of `--json`. A store that two projects list is
  simulated once, under the first (its items counted twice before): the second gives its next store, a link that names
  it is still resolved, and a store not simulated is named. `--critical <milestone>` takes a milestone's short name
  there too, and asks for `<project>:<id>` when two projects have it. An item whose `after_external` is longer than 80
  characters, or is followed by words without a parenthesis, is dated after the item it names
  (`wi-brain-forecast-joint-left-out-said`; docs/gates.md, « What reads them »).
- A session can no longer give itself a green light by hand: a tool edit or a shell call that writes, moves, removes or
  links the proofs the guards and the merge gate read in `<BRAIN_HOME>` is refused by the owner guard (check `override`):
  `public-check/`, `reviews/stamps/`, `merge-ready/`, and in `cache/` what a guard or a gate reads as an answer. Reading
  them, copying out of them and naming them in a text stay free, and the engine's own commands (`brain check --public
  --history`, `brain review`, `brain merge-ready`) go on writing there. It holds on a floor-only machine, and in
  `guard.sh` when no Python can judge. What it does not stop, a program the session writes and runs first of all, is in
  `docs/guards.md`, « The proofs of the brain's home » (`wi-brain-guard-brain-home-stamps`).
- On Windows with Python 3.10, a PATH entry that is a network share's root (`\\host\share`) is searched for `git` and
  `gh` again: it was passed over as a folder with no drive.
- `guard.sh`'s pre-filter starts the guards for a `git` read whose folder is the brain's home, however the folder is
  written; a `git` read in any other checkout still starts no Python. Update as soon as you can (`brain update`).
- The commit guard no longer starts gitleaks for an index that holds no change, as in `git add x && git commit` judged
  before the add: its start alone is most of its time, and it had nothing to read (`wi-brain-guard-gitleaks-cost`).
- The advice on private text in a push to a public repo reads a push made through the Monitor tool
  (`wi-brain-guard-monitor-private-text-note`).
- The guards read the command of Claude Code's Monitor tool as they read a Bash call's: the same refusals, the same
  override, the same deadline. An everyday watch passes. The rendered hooks carry the new matcher after `brain sync`,
  for the sessions started since; a machine with a floor lock gets it once `brain floor lock --apply` is run again
  (`wi-brain-guard-monitor-tool`).
- On a saturated machine the guard answers before `guard.sh` stops it: its longest deadline is 24 s, 4 s under that stop
  (`shell:commit` and `shell:push` had 25 s), and what it reads to decide out of time is waited for 1 s each at most. A
  `guards.deadlines` value over 24 is still accepted and held at 24 (`wi-brain-guard-saturated-deadline-margin`).
- The hand-over note finds its chain and tells the children's true state (`wi-brain-handover-draft-detached`,
  `wi-brain-handover-chain-log-overwrite`, `wi-brain-handover-draft-children`):
  - `brain handover draft` of a coordinator the app detached names its predecessor, the chain log and its last lines;
  - a note written the same day no longer replaces the chain log: it goes beside it (`<name>-2.md`), and the UPDATE lines
    a draft copies are quoted, so that the draft never passes for the log;
  - a question answered since a child's last report is no longer said to wait; where the app runs on another machine, a
    child that ended is listed with its pull request and its question, and one started since the last `brain usage` is
    there.
- The master's watch counts an ended child as open where the app runs on another machine, since the app may resume it
  (`wi-brain-remote-ended-children-readers`), and a lot that started one session is no longer told to hand over at the
  coordinators' threshold (`wi-brain-handover-notice-any-lot`).
- `brain resume` of a coordinator names the stalled children its archived predecessors left it
  (`wi-brain-child-stalled-succession`).
- The installer's first plan, made before the `brain` command exists, says what it cannot list yet: how many rules
  your `permissions.yaml` declares and where, and whether `-Apply` turns Claude Code's telemetry export on
  (`wi-brain-installer-first-plan-whole`).
- `install.ps1 -Apply` run in a Claude Code session goes on when only the schedules are refused there, and gives the
  line for your own terminal; `brain schedule install --apply` refuses nothing when it has nothing to change
  (`wi-brain-installer-schedule-refused-session`).
- `brain uninstall` finds the Claude CLI where the installer finds it, the desktop app's copy on a machine opened over
  SSH included, so the plugin and its marketplace go too; it names the folder the app leaves there
  (`wi-brain-uninstall-remote-claude`).
- The tag check that `preflight.sh` prints takes only an SSH signature by a key of your `allowed_signers`, of that very
  tag, as `start.sh` does (`wi-brain-preflight-verify-tag-kind`).
- `preflight.sh` says when the machine waits for a restart, and when `/tmp` is held in memory, with its size
  (`wi-brain-preflight-reboot-pending`).
- An install cut before its end (a closed terminal, a restart) is taken up by the next `install.ps1 -Apply`, which
  rebuilds the half-made Python environment it left; before, every later run failed on it
  (`wi-brain-installer-cut-venv`).
- `brain item set` and `brain item close` edit a node whose id is quoted in its file (a CodeRef,
  `"code:brain:src/x.py"`) (`wi-brain-item-set-quoted-ids`).
- `brain journal add @FILE` (and `-`) writes one bullet for each line of the file, no longer one bullet of them all; an
  indented line still continues the one before (`wi-brain-journal-file-one-bullet`).
- `brain journal add` without `--title`, and the line of `brain close`, no longer continue another stream's entry of
  the day in a journal kept one file an entry: on a branch, the lines go to the branch's own last entry, else
  `journal add` asks for `--title` and `brain close` starts its own (`wi-brain-journal-add-appends-elsewhere`).
- `brain launch` no longer takes the answer GitHub gives to anybody for a login: where `gh` cannot read the one it holds
  (a locked keyring), the `github` step is a gesture left and the clones wait. It said `done` where any login passes
  (`wi-brain-launch-login-unreadable`).
- `brain launch`, for a GitHub token made for another owner, says which owner to make one for, instead of taking the
  machine's own repos out of its recipe; it never asks one token for two owners' repos, and a repo GitHub did not answer
  for is said, and may be a renamed one (`wi-brain-launch-servers-review-lows`).
- `brain launch --apply` writes the pre-push hook in the checkouts that are here while the clones wait for the GitHub
  login. Hooks switched off (`core.hooksPath` on `/dev/null`) and an older hook of the brain's in a shared folder are said
  as they are (`wi-brain-launch-servers-review-lows`).
- `brain prepush install` never writes through a hook that is a link, which changed a file outside the checkout: it exits
  1, and says where a dead link, or one to a hook of the brain's, leads. `brain launch` gives the gesture for a dead one
  in the checkout's own git folder. `brain prepush install` finds the hooks folder with a git older than 2.31
  (`wi-brain-launch-servers-review-lows`).
- `start.sh` refuses its own example, `--repo OWNER/REPO`, before anything runs, and its plan says when `gh` is missing with
  no home install (`wi-brain-launch-servers-review-lows`).
- The GitHub token that `brain launch`, `start.sh`, `preflight.sh` and [`docs/launch.md`](docs/launch.md) tell you to make
  has Commit statuses read and write, beside Contents and Pull requests: without it `brain review stamp --pr` ended with 1
  on that machine. On a token made before, add the permission on its GitHub page; nothing is pasted again
  (`wi-brain-launch-token-commit-statuses`).
- The guard of the texts written to a public repo reads what follows a `${...}` whose heredoc holds an apostrophe, and,
  where bash and dash disagree on an apostrophe in a quoted default, what each of them runs
  (`wi-brain-message-guard-lows`).
- `brain item set` with an item's alias keeps the milestone you give as yours, as with its id; `brain milestone apply`
  no longer attaches a guess to an item already placed in another store's milestone; `brain resume` no longer counts a
  guess that no longer stands among the proposals waiting for you; a guess whose milestone became a wave or an era is
  said so (`wi-brain-milestone-guess-review-lows`).
- What `gh` or `brain merge-ready` says on an error is searched for secrets whole, then cut, before it reaches the night's
  digest: the merge gate still cut first, and half a token matches no pattern (`wi-brain-night-digest-scan-first`).
- The night's merge gate, before `night.merge` is turned on (`wi-brain-night-gate-before-merges`):
  - it runs its commands from `<BRAIN_HOME>` and the engine with `python -I`, never from the lot's folder, where a file
    of the lot could stand in for a module of the engine;
  - a PR is the lot's when its repo and its branch are those of the lot's worktree before the night's first session,
    never a fork's, and its head a commit of that branch made since then. The branch was read after the
    session, which could have switched to another's, and any commit the worktree had fetched passed. Queue a lot with
    its worktree on its branch: a PR from another branch is held;
  - with no merger declared in config.json (`merge.merger`, or the repo's `merge.repos` entry), it merges nothing;
  - the digest lists a PR that someone else merged, from another branch or while the gate ran, under « Merged by someone
    else », not among the night's own merges.
- The night asks GitHub which pull requests of a lot's branch were merged since it began, after the lot, however it ended,
  and again after each later lot. One that the lot's result does not name, one merged after the gate held it, an open one
  whose auto-merge is armed, or no answer, is in the digest and stops the night: a merge was known only from the lot's own
  word (`wi-brain-night-lot-merge-in-force`).
- The night skips a lot whose brief or worktree changed since it began, or that was made ready since (another lot's session
  may have done it), and one on no branch, whose origin names no GitHub repo, or whose worktree holds a
  submodule checked out or another repository, which it could not watch. An origin by an
  SSH host's alias is named by `gh`. `brain night plan` says it too.
- A night's session is known in more cases (`wi-brain-night-marker-review-lows`): `brain queue apply`, `brain release tag`
  and the owner's other actions refuse under its marker alone; one that cleared the marker is known by the run's process
  whatever `BRAIN_HOST` says, and by the run's command line when it moved its `BRAIN_HOME`. The denied commands cover an
  engine called by its path.
- The digest of a crashed night gives the crash's reason beside what a lot left running, not one in place of the other,
  and names the programs that ran when a turn was stopped at its bound.
- A scheduled `brain night run --apply` starts at its times alone: the task that `brain schedule install` writes tells the
  Task Scheduler and systemd to refuse a start on demand (`Start-ScheduledTask`, `schtasks /run`, `systemctl start`). One
  installed before is updated by the next `--apply`; the other schedules do not change (`wi-brain-night-start-guard`).
- A night's session may run `brain views --pr --no-merge`, in that order too: a denied command's rule stopped it, though it
  merges nothing. The engine still refuses each form of `brain views --pr` that merges
  (`wi-brain-night-views-pr-no-merge`).
- The night compares a lot's whole worktree when the lot's folder is inside it, sees a file put in the folder of a
  submodule not checked out and a repository made over tracked files, and no longer skips a lot because a file was held
  at one reading only. A skip names the first paths or configuration keys that changed (`wi-brain-night-watch-lows`).
- An origin on another host (GitHub Enterprise) no longer passes for the repo of that name on github.com. After a lot,
  its own branch is asked about first, and the lots left unasked are named; a pull request in another lot's row is no
  longer listed as never gated; a merge made after a night was killed is no longer said made during the next one.
- `brain spec show` refuses a file that a link inside a folder the owner's dossier links to leads to, as its page said;
  a link from the dossier to the whole repo no longer refuses every document, nor does a file system that numbers no
  file (`wi-brain-owner-reach-review-lows`).
- `brain project add` and `brain check --all` warn when a project's name is a word of the engine or stands already in a
  public repo that is on this machine, with the count and the first places, before it refuses that repo's pushes
  (`wi-brain-private-name-common-word-warn`, `wi-brain-public-derive-public-repos`).
- `brain check --public --private-text` passes what the repo's last release holds already, a note that quotes it, and
  counts and places it in a note; a passage that no release holds is still refused
  (`wi-brain-private-text-engine-quotes`).
- `brain record check` warns of a record not archived yet whose text was read in another code page (« Ã© » for « é »), which a
  Windows PowerShell 5.1 script saved without a BOM writes (`wi-brain-ps51-script-bom`).
- A finding of `brain check --public` whose file has its `public.allow` entry in another worktree of the brain, or
  merged and not pulled, comes with a note that says which and what to do first (`wi-brain-public-allow-order`).
- The check `brain merge-ready` runs on a pull request's head reads as text the lines a merge itself adds to a file git
  calls binary; a comment of a `.gitattributes`, and the base's own `.gitattributes` over no new file, no longer refuse
  the PR as Git LFS (`wi-brain-public-check-here-review-lows`).
- `brain check --public` lets a line of an append-only file (a journal, a decision log, a graph's nodes) that holds a
  denied term pass when the remote's default branch holds it word for word, and counts it in a note; a new line is still
  refused (`wi-brain-public-check-published-history`).
- The advice for a remote whose default branch is unknown asks for that branch's real name and gives the way back after a
  wrong one, and `brain gate` gives the step that fits when the check could state no range
  (`wi-brain-public-stamp-range-lows`).
- During a quiet, a message that cannot be kept for the sum-up is said not sent, and the alerts pass goes on: the critical
  alerts of the projects after it were lost (`wi-brain-quiet-held-unwritable`).
- **The quota forecast reads one account.** On a machine that moved to another Claude account, `brain usage quota` set
  the new account's reading against the dollars both had spent: a conversion several times too low, a pace of several
  hundred percent, and « open no new wave » from the old account's spending. The forecast, its conversion and its pace
  now read the readings and the sessions of the session's account; an `account` line says what was left out, and what
  names no account, which still counts. An account with too few readings says so and borrows nothing. One name over two
  weekly windows, or whose percent falls inside one, is said too (a seat that keeps no login). The usage governor takes
  a forecast's percent for a reading of the same account only, and never a lower one through an account it does not
  know. With one account the figures are the same; those two warnings and that last rule hold there too
  (`wi-brain-quota-pools`, a first slice).
- A `/clear` or a `/resume` no longer stops the session's background commands: Claude Code goes on, and so does a server
  it started (`wi-brain-reaper-session-end-reason`). At a real end, the reaper stops the processes it recorded even when
  `/proc` is slow, and the whole group gets the last signal, not only the processes it had listed
  (`wi-brain-reaper-survivors`).
- A decision record that another program held for an instant (a Windows lock, an antivirus) comes back at the next read:
  its absence is said, never kept. The records' snapshot of an older engine is written over, and removed once the records
  are sealed (`wi-brain-records-locked-file`, `wi-brain-read-snapshot-lows`).
- On Windows, a store file written while a program holds its new copy open no longer leaves that copy
  (`<name>.<pid>.tmp`) beside it; `brain queue` and `brain projects` no longer end in a traceback when a project's
  production folder is on another drive than its root (`wi-brain-records-writers-lows-3`). The 0.13.0 entry of
  `wi-brain-refused-advice` said that only a short path needs the feature's repo: the command never needs it, only the
  library call `features.link` does.
- `brain refresh` that fails in a main checkout, where it only checks, says so and names what to run: `brain sync` in a
  brain kept in one checkout (`wi-brain-refresh-one-checkout`).
- `brain release pin --write`, `brain update` and `brain migrate` keep the layout of what they do not change in a JSON
  file: a one-line array or object of `config.json` stays on its line, where it was written back one item per line and
  showed in every pin PR's diff. A member they add takes the layout of its container.
  A missing final newline and mixed line endings stay too, where they were made regular
  (`wi-brain-release-pin-json-reflow`).
- `brain adr revisit` leaves out what is met in the letter only: a `config.json` key set by the decision's own PR, a
  delay counted from something else than the decision (« after a month of use »), and what a consequence clause names
  (« then 0.3.0 ») (`wi-brain-revisit-report-false-met`).
- The YAML cache leaves out a worktree of a repo nested in the brain's own when a glob of `classes.stores` seals that repo;
  the floor of a bare repository holds its worktrees alone, no longer every project of the folder around it
  (`wi-brain-sealed-caches-review-lows`).
- The secrets guard no longer refuses a commit for the SHA-256 of a file whose name holds « token », « secret » or
  « key » (a copied folder's manifest, `"src/accounts/token.ts": "<64 hex digits>"`): the file the line names is read
  as the commit records it, and the line passes only when its bytes give that digest. gitleaks' `generic-api-key`
  findings are checked the same way. Any other value of that shape stays refused, and nothing passes under `machines/`
  or `memory/` (`wi-brain-secret-guard-file-digests`).
- The commit's secret scan and `brain check --public` no longer take the name of a secret for a secret, when the key
  says it is a name (`token_file`, `secret-name`, `secretKeyRef`) and the value is made as one (`hub-notes-vapid`,
  `LAB_API_TOKEN_2`); not under `machines/` and `memory/`, nor for a bare `secret:`, whose value can be a signing key in
  words (`wi-brain-secretscan-flags-secret-names`).
- The secret scan reads a line in a time that follows its length: a line that repeated a key word with a dot cost the
  cube of it, 14 s for 4,000 characters, enough to time a commit's guard out; the same lines match
  (`wi-brain-secretscan-pattern-cost`).
- `brain check --all` no longer says that a waiver of `shared_ids` is no longer needed on a machine that lacks one of
  the registry's stores, which may be the one that shares the id (`wi-brain-shared-ids-stale-adr`).
- `brain tidy` keeps a submodule's folder that was moved by hand out of its clone: its `.git` file names a repository
  that is not there, so the changes in it may be nowhere else. A repository in which a file git
  may read (`HEAD`, a ref, `info/attributes`...) is a pipe, a device, a link or far too big is kept at once, git not run; a filter of your
  own `~/.gitconfig` written `python -m MODULE` takes no module lying in the found folder (Python 3.11 and later). A
  clone made by `git init --shared` goes as any other (`wi-brain-tidy-git-config-lows`).
- On Linux `brain tidy` and `brain close` no longer keep a finished worktree because a process names the one beside it
  (`x-2` held `x`), nor because the shell that called them names it (`cd / && brain close ...`): a shell that only waits
  for the command holds the folder it stands in, no longer the ones its command line names. One that the asking
  session was itself started in still stays, and the reason now says that `cd` does not free it: another session's pass
  removes it once this one is closed (`wi-brain-tidy-holds-too-much`).
- `brain tidy` keeps four things it could lose in layouts out of the ordinary: a worktree made in a bare clone under a
  name of git's own (`branches/x`, `modules/x`), a temp clone that a worktree elsewhere depends on, one with a file git
  is told not to look at (`skip-worktree`, `assume-unchanged`), and the record of a worktree renamed by hand, or whose
  disk is away while a file lies at its mount point; for a renamed one the plan gives the `git worktree repair` to run.
  A `~/.cache/brain-tmp` that is a link to another disk is swept as any other, a temp folder that is a mount says so,
  and what another pass removed at the same moment is said `gone`, no longer `failed`. `brain lot check` proposes to
  forget the lot's own missing worktree alone, never `git worktree prune`. The hook that looks at the disks waits two
  seconds for one that is away, so the budget's notice is no longer lost with it; a line that waits for the main thread
  no longer starts Python at each subagent's call, and is said at the main thread's next one; and one btrfs disk seen through two subvolumes is said once
  (`wi-brain-tidy-hourly-review-lows`).
- `guards.refuse_token_read`: a Grep over the brain's home is judged on every pattern of its `glob` (several patterns,
  classes such as `[^a]`, several or nested groups of braces), read wider than ripgrep does; a glob the guard cannot
  decide counts as one that reaches the machine's token (`wi-brain-tokenguard-grep-globs`).
- `brain update` in a brain whose first commit is still to make moves `engine.pin` with the engine and leaves it to
  that commit; before, it spoke of a detached HEAD and left the pin at the old version
  (`wi-brain-update-no-first-commit`).
- After an update, the files that `brain sync` wrote and nothing committed are named (`wi-brain-update-names-synced-files`).
- The update's plan shows a long CHANGELOG in short (each version, what its upgrade asks, how many entries the rest
  holds) with the link to it whole, so the steps stay in sight; `--json` keeps it all
  (`wi-brain-update-plan-short`).
- `brain wave close-merged` proposes only what a merged pull request finishes: the open items a changelog fragment is
  named after. It leaves open, and says, an item that still holds work (`props.left`, `props.open`,
  `props.external_blocker`, their dated forms, a `progress` record that says « left: », a standing item), and lists apart
  those that a title alone names (« named by a merged pull request, not closed »; `--json`: `kept`, `named`). Before,
  `--write` closed every item a merged title named, the pull request that only filed it included. `brain wave plan`,
  `propose` and `next` keep open the same items that hold work, a question included; `wave plan` and `next` name the
  ones close-merged will not close (`merged.titled`) (`wi-brain-wave-close-merged-finished-only`).
- In a linked worktree of the brain, `notes/scopes_graph.md` is written by `brain sync` and checked by `brain check`
  from that worktree's own files (`wi-brain-worktree-own-config`).
- A claim taken in the background whose job dies without a word is said not taken once its time is past
  (`wi-brain-claim-job-watchdog`).
- The archive guard's question to gh ends at its bound also when gh runs behind a launcher that holds its output, and
  a PATH entry without its drive is no longer searched for gh or git on Windows (`wi-brain-archive-gh-hardening`).

### Changes

- The engine's CI: a pull request runs the Windows suite once, on Python 3.12, in four parts (`pytest --shard K/N`); a
  push to main runs it whole on 3.12, with the coverage; each night, on a tag and on the pull request that moves the
  version, it runs whole on 3.10 and 3.12.
- The guard's soft deadline follows the machine, longer only and never past 24 s: per category, the larger of the
  configured one and the one the machine's own runs of the last 7 days ask for (measured once a day by `brain sync` and
  `brain refresh`), and 24 s at once when the guard's start alone took more than half of its deadline. What happens out
  of time does not change; the message says where the deadline came from and `brain perf --categories` lists the ones in
  force (`wi-brain-guard-deadline-follows-load`).
- The guard answers sooner and refuses the same calls: its patterns are compiled at their first use (`brain.lazyre`),
  the modules one check needs load in that check, and `git rev-parse` is asked once per question for a call. An
  outbound call and a public commit no longer parse the whole private graph: `<BRAIN_HOME>/cache/private-ids.json`
  (hashes only, refused to a session's writes) says which texts cannot hold a private id, and any other text is judged
  by the whole index as before (`wi-brain-guard-faster`).
- The owner guard refuses, as `security-settings`, a session's `claude` command that would start a session with fewer
  guards than its own: the permissions skipped, a wider permission mode than the owner's default, or the hooks dropped
  by `--bare`, `--safe-mode`, `--restricted`, `--setting-sources`, `--settings` or a variable set in the same call
  (docs/guards.md, « A session that starts another »; `wi-brain-guard-headless-session`).
- With `public.message_guard` on, a text that `gh` writes to a public repo (a pull request, an issue, a comment, a
  release) is refused before it is sent when it holds a passage of a private repo of this machine, or a private ADR's
  id or title; a `Contract:` line may name its ADR by its id (`wi-brain-guard-pr-text-public`).
- The commit guards (secrets, conflict markers, a public repo's private terms, the boundary, generated files) read the
  ignored files that a `git add -f` of the same call stages, and `git stage` as `git add`
  (`wi-brain-guard-public-commit-paths`).
- `docs/night.md` records the check, with the real Claude Code CLI, that a guard's card is denied in a night's session,
  where nobody can answer, in the mode `bypassPermissions` too, and how to check another version
  (`wi-brain-night-prompts-proof`).
- `brain queue` opens what changed since the last run instead of everything, with the same output
  (`wi-brain-perf-budgets`). A store's nodes and edges, and the stores its edges reach, are read from one snapshot of
  the read index each; a transcript found without a denied call is not opened again while its size and time stay the
  same (`<BRAIN_HOME>/cache/denials.json`: no text, safe to delete); the desktop app's session files are parsed only
  when they change. On a loaded Windows machine: 112, 90 and 23 s before, 8.3, 6.1 and 8.6 s after. `brain usage --by`
  reads the store from the same snapshot. The first run after a store changed still reads all of it
  (docs/performance.md).
- `brain check --public --history` and `brain merge-ready` read a pull request's title and body against the personal
  graph too: a private ADR's title or an id is refused there, also when the ADR is not merged yet or merged and not
  pulled here. A `Contract:` line may name its ADR by its id (`wi-brain-public-check-pr-text-graph`).
- `brain check --public` and the public commit guard refuse a line that copies a node of the private scope tree or
  registry: an id with its own title, parent or class floor, in any order, on one line or as a YAML block. An id alone
  passes (`wi-brain-public-scope-tree-copy`).

## 0.13.1 — 2026-12-26 — The guard's pre-filter reads whole words

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` (not pushed) and runs `brain sync`. A brain whose `config.json`
   declares `engine.installer`: merge the PR that moves `engine.pin`, then `brain release apply` instead. Do it on every
   machine: until then its guards run without the fix below.
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered: a session already open keeps
   the old ones.
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`); by hand,
   `brain check --public --history` in any checkout they did not stamp, before its next push.

Nothing to run for the rest: no format, key or command changes.

### Fixes

- `guard.sh`'s pre-filter reads a discarded redirection and the folder of a `git` read as whole words, so the guards
  judge every call they are meant to. Update as soon as you can (`brain update`).

## 0.13.0 — 2026-12-25 — wave s18: tighter default refusals, the owner's day (brain today, brain agenda), reviews that count on every machine, night sessions that cannot merge by themselves

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` (not pushed) and runs `brain sync`. In a brain that pins no
   engine it does not: run `brain sync` there yourself. A brain whose `config.json` declares `engine.installer`: merge
   the PR that moves `engine.pin`, then `brain release apply` instead. Until then the commands this release adds are not
   there (`brain owner`, `brain today`, `brain agenda`, `brain leftovers file`, `brain usage --by tree`). Do it on every
   machine, and in the brain's CI, before you write any of the new keys (« The new keys », below).
2. **Restart the Claude Code sessions**, and `brain tui`, so that they run this engine and the hooks `brain sync`
   rendered.
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`); by hand,
   `brain check --public --history` in any checkout, worktree or branch they did not stamp, before its next push.
4. **Clear what the public check newly refuses**, in each checkout of a public repo that step 3 reports as `refused` or
   `failed` (a brain with no `public.repos` has nothing to do): until it is clear, the checkout gets no stamp and the
   push guard refuses its pushes. `brain check --public --history` there names each finding.
   - A shallow clone: `git fetch --unshallow`.
   - A clone where the remote's default branch is unknown: `git remote set-branches --add origin main`, then `git fetch
     origin`; when that branch is not `main`, name it instead, then `git remote set-head origin --auto`.
   - A finding in a commit already pushed on the branch: make the branch again without it, in a new pull request. The
     check read only the commits not pushed yet.
   - A file named `notes/owner/card.*` or under `notes/owner/dossier/`: take it out of the public repo, and out of the
     branch's commits too (make the branch again, as above). They are the owner's new private formats.
   - A symbolic link whose target names a home folder or a private term: take it out, or, for a home folder, make it
     relative. The check now reads the target's path.
   - A history git cannot read: repair that checkout. It was read as empty.
5. **Let a reviewing machine's GitHub token post a commit status**, if that machine runs `brain review stamp --pr` with
   a fine-grained token: add « Commit statuses: read and write » to the token's permissions on GitHub. The stamp is now
   posted on the pull request too, so that another machine's merge gate reads it. Without the permission the command
   exits 1: the stamp is written on this machine, and a merger on another one does not see it. Once it is added, run the
   same command again. In an organization's repo, also name the reviewer's login in `merge.review_signers`
   (`config.json`): the default, the repo's owner, matches no one there. The list replaces that default for every repo:
   keep the owner's login in it.
6. **Run the brain's check as its CI does**, once, if a CI runs `brain check --all`: `BRAIN_STRICT=1 brain check --all`
   (PowerShell: `$env:BRAIN_STRICT = '1'; brain check --all; Remove-Item Env:BRAIN_STRICT`). It now refuses, everywhere,
   a scope tree that `config.json` names and that is missing; and in CI a key written twice, an empty `classes:`, a
   class floor under another key, and a registered store that holds nodes and no `schema.yaml`. Until you fix what it
   names, that CI is red.
7. **Run `brain launch` again on each machine it set up**, Windows included, then `brain launch --apply`, in your own
   terminal, for the pre-push hook its clones lack: until then a push made outside a Claude Code session from such a
   clone is not checked. It leaves, and names, a checkout that has another pre-push hook or keeps its hooks elsewhere.
   The GitHub step, settled before, may show `todo` where a token is due (a recipe that says `github: token`, or a Linux
   machine whose recipe says nothing):
   - a private repo of the machine the token does not read: add it to the token's list, or its clone and its pulls
     fail;
   - a token that reads other private repos: cut its list, or declare the machine's `projects`;
   - an account's login, or a token with no expiry: make a fine-grained token with an expiry and paste it into the line
     the step prints, or say `github: login` on a Linux PC of your own.
8. **Delete the old copies of a confidential store**, once per machine: the folders `<BRAIN_HOME>/cache/yaml` and
   `<BRAIN_HOME>/cache/index`. It concerns a project whose class is confidential or stricter and whose root, or one of
   its stores, is in no git checkout, and a repo under a machine path that `classes.stores` classes so (`~/vault`, say)
   with a linked worktree outside that path. The engine kept their titles and texts there in clear, and removes an old
   copy only when it reads that file again. It costs one slower read.

**What else newly refuses, by default**, and needs nothing beforehand:
- the merge gate sets aside a public stamp that does not hold every commit of the pull request beyond its base, and runs
  the check itself;
- `brain alerts` raises more, so `--fail-on` may exit 1 and a phone may ring where they did not: a green pull request no
  one merges for an hour (`green-prs`, `warn`, new), a code index 500 commits or more behind (`warn`, was `info`), a
  child session stopped with work that is only in its folder (`error`, was `warn`).
  `alerts: levels: {green-pr: info, code-index: info, child: warn}` in `projects.yaml` quiets them; each key sets every
  alert of its source, so `child: warn` also raises a child whose turn ended (`info`), and `code-index: info` also
  lowers a missing index (`warn`);
- `brain alerts --fail-on` exits 1 for an alert the last pass left open whose source was not read this time (an error, a
  missing file or repo, or `--quick`): `brain alerts resolve KEY` closes one whose source will not come back;
- a project whose `stacks:` cannot be read has an alert of its own, `stacks:unreadable`: fix the entry it names;
- `brain tidy --apply` exits 1 when git does not answer for a repository, and keeps more: a temp folder that holds a
  `.env`, a key, a database, a git worktree, work not pushed, or a repository whose own git config is not a plain
  clone's; a worktree with such a file inside a virtual environment or a tool's folder, a rebase or a merge in progress,
  or commits made in it that no branch holds;
- `brain launch --apply` now installs the pre-push hook, which refuses a push to `main` or `master` and a forced one;
- a night's session is refused the engine's own merges (`brain ship`, `brain views --pr`), the plain spellings of a merge
  by `gh` or `git`, and `brain decision answer`, `brain queue done` and an answer written by `brain record ddr`;
- `brain spec show` refuses the owner's card and dossier, and an id whose path leaves the project;
- `brain decision answer --batch` refuses by their label two options that only « (Recommended) » tells apart: give the
  number;
- a store's write stops, the old file whole, when the disk has no room for a second copy of the file;
- `brain decision answer --captured` refuses, before it writes, when the running engine is not `engine.pin`;
- `brain adr new` stops before it writes when one premise is given twice with two values;
- `archive_session` also judges the worktree the desktop app leases to the session.

**What else changes by itself**: the first alerts pass sends once each open alert an older engine had left `throttled`.
The next `brain sync` may file a revisit question for a decision whose premise, on a node of another store, was met all
along. The scout's ruleset is 16: `brain audit --write` writes `notes/audit.md` again. `brain merge-ready` and `brain
ship --run` wait up to 45 minutes for a CI check still running, instead of 10. `brain sync` on a branch no longer stamps
the features' status: the default branch's writer does. The index of `brain features search` is rebuilt at its next read.

**The new keys**, all optional, each to be written only once every machine and the brain's CI run this release, since an
older engine does not know them: `automation.archive_scope`, `usage.guard.allow_scope`, `public.message_guard` and
`merge.review_signers` in `config.json`; `backlog:`, and the source `green-pr` under `alerts: levels:`, in
`projects.yaml`. If you use more than one Claude account on a machine, run `brain seat` in a desktop app session of each
account: it prints the line that ties that account to a seat. Run it in your own terminal, with your alias in place of
`@ACCOUNT`.

**The formats that moved ask nothing**: the owner's card and dossier, the push-back's state and the usage lift's line are
new; `config.json`, `projects.yaml` and the seats of `machine.json` gain optional keys; the session record's schema
changes in its descriptions only. Every data file 0.12.1 wrote is read as it is, and none needs a migration; only derived
files (the public stamps of step 3, the caches, the search index) are made again. Nothing to run for the rest.

### Added

- `docs/alerts.md` says what another alerting tool must read and leave to take the place of `brain alerts --notify`:
  the alert events, how a key folds, the state and history files, and which part of the brain reads each.
- `brain item add`, and a lesson that becomes an item (`brain lesson add` and `seen`, `brain lint lessons --propose`),
  print the three open items closest to the new one by the rare words of their titles: a double is seen where it is
  born, never refused.
- `brain ship --run`, once its run is over, prints the three open items closest to each pull request it merged that the
  pull request does not name: work delivered under another item's name. Silent without a planning store.
  Neither shows an agent's session a title of the personal sphere, but its own project's.
- `installer/start.sh`, the first start on a bare Linux machine, run from the engine's public clone: it installs
  PowerShell and `gh` in your home, starts the GitHub login in your browser, clones your private brain, verifies the
  engine's tag against your brain's `allowed_signers`, starts the Claude login when Claude Code is there without one,
  then prints the preflight's remaining gestures. A plan without `--apply`; no `sudo`, and the installer stays yours to
  run ([`docs/launch.md`](docs/launch.md), « The first start »).
- `brain.forecast_joint`: the projects of a scope-tree node simulated together, in one run, where `brain forecast
  --all` runs each alone. One model of the projects' own (every item and milestone named `<project>:<id>`), one
  capacity for the scope, counted once, one scheduler order over every project, and an item that waits on another
  project's open item (`after_external`, an external gate) dated after it; the result is a forecast with, under
  `joint`, each project's range from the same futures and the links resolved (`wi-brain-forecast-joint`).
- `brain forecast --scope <node>` runs the joint forecast on a scope-tree node that holds several projects (`global`
  too): its projects simulated together, each project's range from the same futures and the links resolved in the
  text and under `joint` in `--json`, the result kept in `<BRAIN_HOME>/forecast/@scope/<node>/latest.json`. `--all`
  still runs each project alone (`wi-brain-forecast-joint`; docs/gates.md, « What reads them »).
- `brain launch` has a `claude` step: whether Claude Code is logged in on the machine and until when (with the days left
  once they are under 14), with `claude auth login` as the gesture when it is not. It never reads the account or a key,
  and asks for nothing where the desktop app brings its own login ([`docs/launch.md`](docs/launch.md)).
- `brain next` names the open items that look finished, and closes none: *delivered, to close* when the release their
  blocker waits for is pinned and holds the pull request they record (the blocker's start is shown), or when that pull
  request is merged and they wait on nothing; one doubt keeps an item out, any word the rule does not know included.
  *To look at* for a brainstorm whose answers are recorded and a parent whose `props.lots` are all closed, until
  `props.left` says what is left (`--json`: `delivered`, `look_at`).
- The releasers' public keys are published at the root of the repository, `allowed_signers` (the releasing brain's
  file, copied as is), with a `SECURITY.md`: how to report a vulnerability, how a stranger verifies a release tag with
  that file (`git verify-tag`, or `ssh-keygen -Y verify` alone) and why from a copy kept outside the clone, how a key
  change is announced and chained through the tags. Where no key can verify a tag (no releaser in `members.yaml`, no
  `allowed_signers` beside `config.json`), the « not verified » line of the installer and of `brain update` now
  points at `SECURITY.md`; neither reads the file the tag itself carries. The file holds two keys:
  `SHA256:cN3wUb2pr3nIc51eO5eeUxvB8wrMf+LVbtvrRmAH1Bs`, which signed v0.3.2 to v0.12.0, and
  `SHA256:nPkYdkQuq2+rlLXe/6c5nSZEBkLAeS/7uQr4Z5UqFzs`, which signed v0.12.1 before any release carried it
  (`SECURITY.md`, « When a key changes », says what to check instead). Tests verify the real v0.12.0 and v0.12.1 tags
  against the published file, fetched alone as `brain update` and the installer fetch them.
- `docs/stacks.md`: what each key of a stack of `projects.yaml` does, its default, and which command says when it is
  wrong; a test holds the page to the keys the engine reads. No behaviour changes.
- A finished session can be archived without the owner's card along the whole chain of coordinators: config.json
  `automation.archive_scope: "chain"` lets a coordinator archive, and turn Remote Control off on, a session that a
  coordinator it relieved started, through any number of hand-overs. Each link is read in the desktop app's own files,
  every condition of the archive case holds, and any doubt it sees gives the card: a question the owner has not answered
  themselves, their message under an hour old, a proposal card, a wakeup or a cron still standing, a point left, a
  session that ran on another machine, a file that cannot be read, a transcript written to meanwhile. It does not see a
  request without a question mark outside the wrap-up's `ask`, nor commits never pushed (docs/guards.md, « The chain »).
  The default, `"children"`, is the behaviour of 0.12.1; the key is the owner's, to be set once the brain's CI runs this
  release (an older engine ignores it with a note, but its `brain config --check` refuses it in CI), and
  `session-archive` at `auto` still decides that no card shows. `brain automation explain session-archive` and the
  cockpit's settings show it (`wi-brain-archive-auto-never-seen`).
- `brain sessions`, `tree` and `show` print `waiting` instead of `idle` for a session whose turn ended with a background
  task still running; `tree` and `show` also say what it waits for: the command, agent, workflow or monitor, since
  when, and how long the same kind took before in that session (a range when its runs differ much, nothing when it
  completed none). Read from the transcript at zero token
  (`wi-brain-background-wait`): the end of a task is its notification or a TaskStop, and a task the session's process
  took with it, by ending or starting again, or the machine did, is no longer awaited, nor a monitor past its own time
  limit. Of a command only the known programs it runs, their subcommands and script files are shown (`python -m pytest
  tests`), in the text as in `--json`: any other word may be a secret. `--json` keeps `state` idle and adds `background`. A
  server left running reads as a wait too: nothing in a transcript tells them apart. No overdue alert, and the cockpit's
  states do not change.
- `brain usage --by wave` and `--by version` (`wi-brain-cost-rollup-wave-version`): a wave's cost is that of its items'
  sessions, plus the sessions that serve it without an item (coordination, reviews): by the wave their title names, else
  their sub-sessions' waves, else those of the session that started them. A version adds the waves that shipped as it,
  or are planned as it. A session on two waves is shared between them, never counted twice, and what no wave holds or
  nothing says is a row of its own, so the rows add up to the window's cost.
- `brain alerts` lists the green PRs no one merges in one alert (`green-prs`, source `green-pr`, `warn`): the open PRs of
  the registry's GitHub repos that have a checkout on this machine, whose checks are green, with no conflict and no
  review finding left open. The eight that have waited longest are named, each with how long it has waited, whose word
  it needs and the machine that merges the repo when it is another one; the others are counted. It opens once a PR has
  waited an hour. A PR whose review stamp is not on this machine is listed as « review: unknown on this machine », and a
  repo `gh` could not read is named with its last reading, never counted as nothing waiting. A repo is asked with one
  `gh pr list`, or two while GitHub computes its conflicts; not again for half an hour once read, at each pass while it
  cannot be; never with `--quick` (`wi-brain-green-pr-waiting`).
- A project whose items live in another project's store declares it in the registry, `backlog: {in: <project>[:<store>],
  where: <clause>}` (`brain.hosted`, grammar 1: `{repo: ...}`, `{module: ...}`, `{any: [...]}`, `{all: [...]}`, exact
  matches; a host may be hosted itself, at any depth). `brain wave plan`, `wave propose`, `wave placements` and `brain
  next` plan it from its host's store, filtered, with the host's records, claims and items as context; a backlog that
  cannot be resolved (a clause the engine does not know, a host not loaded, a cycle) is refused with exit 2, and the
  wave commands that act on whole waves (`add`, `close`, `check`, `close-merged`, `rename`, `import`, `retro`) refuse a
  hosted project and name its host. `brain check --all` checks the key and resolves the host chains. `brain wave plan
  --open` cuts the lots of the open items in no wave, and `--where K=V` narrows a plan (a narrowed plan says to close
  its merged items by hand). The host's lifecycle types a slice's items: a merged item of a life host stays open to its
  owner, as the host's `close-merged` leaves it. `wave propose` drafts a store with no wave from the first place
  (`wi-brain-hosted-project-plan`).
- `brain today` lists the owner's open tasks at zero token: overdue, due today, scheduled today, then the next actions
  by area, per project and sphere of the scope tree (`--project`, `--scope`, `--all`, `--json`); `brain agenda --week`
  the same over seven days. The tasks that wait on someone, are blocked or come later are counted. The cockpit gets an
  Agenda tab (`T`: filters `bucket` and `sphere`) and its card, and the project selector says each project's tasks
  overdue or due today, global's being every project's whatever a filter hides. In an agent's session these commands
  and this tab show no task of the personal sphere but its own project's. A project with no graph here is said to have unknown
  tasks, never none. An unknown `--project` or `--scope` counts that sphere's names there instead of listing them
  (`wi-brain-life-agenda`).
- A goal put aside (a milestone of status `deferred`) is not on `brain today`, `brain agenda` and the Agenda tab, as a
  work item put aside is not (`wi-brain-life-review`).
- A store missing outside its project's root is named by its path in `brain today`, `brain agenda` and their `missing`
  key (`--json`), and in an agent's session by « a store outside the project's folder » (`wi-brain-life-review`).
- In an agent's session `brain today` and `brain agenda` do not name the path of a personal project's store when they
  run in a linked worktree of a project that lists it, nor show the tasks of an unregistered folder inside a personal
  project's root, nor the items a personal project keeps in the store of the session's own (`backlog:`): these items
  are counted (`tasks_left_out` in `--json`) (`wi-brain-life-review`).
- `brain agenda --ics` keeps in the brain a store that is inside a confidential project's root, or a checkout its
  `repos:` or `production:` name, when only another project lists it, or when it is read from its own folder in a
  checkout whose top is another project or in a repository inside a linked worktree (a session's `brain today` and
  `brain agenda` leave such a folder of a personal project out too), and the items a confidential project keeps in
  another's store when that store is read from a copy the registry does not name, inside a registered checkout or not,
  or with a linked worktree's registry. The own store of a project registered inside a confidential project's root goes
  by its own project's class, unless the confidential project lists it too. It refuses, in every mode, a class floor
  that nothing reads: a key written twice, an empty `classes:`, a floor indented under another key, a scope tree or a
  registry `config.json` (or `BRAIN_SCOPES`) names and that is missing (`wi-brain-life-review-follow-ups`).
- `brain agenda --ics` does not replace a whole export with a partial one when a project or a store of the scope is not
  on this machine and tasks of that export are in no store here: exit 1, and the file stays. It names the tasks whose
  status a calendar has no word for (a `deferred` one is left out without a line), counts a task it keeps once, says
  that the export before is still there after a failed write, an unknown scope or an unreadable registry too (not an
  unknown `--project`, which ends the command before it looks at the file), and refuses a store whose nodes folder
  cannot be listed (`wi-brain-life-review-follow-ups`).
- In an agent's session, a folder under a root that a personal project shares with another is left out whatever their
  names; a project that shares one store with a host keeps the tasks of its own stores; a goal or a task that depends on
  an item another project keeps there (`backlog:`) is not said stuck once that item can move or is done; the cockpit's
  project selector leaves out of its count of due tasks the ones the Agenda tab leaves out
  (`wi-brain-life-review-follow-ups`).
- `brain agenda --review` says that an inbox folder cannot be read (`inbox.state` `unread` in `--json`), not that the
  inbox is empty (`wi-brain-life-review-follow-ups`).
- `brain agenda --review` prints the owner's weekly review at zero token, writing nothing: the notes that wait in the
  notes home's `inbox/`, the tasks overdue, the goals (the owner's open milestones) none of whose items can move, the
  tasks that have waited on the same person or event for more than seven days, read from the store's git history, and,
  in the first seven days of a month, the tasks put aside (status `deferred`). It takes `--project`, `--scope`, `--all`
  and `--json`. An agent's session reads no task of the personal sphere but its own project's, and the inbox only from
  a project of that sphere (`wi-brain-life-review`).
- The owner's commands, in the less usual cases (`wi-brain-owner-commands-lows`): `brain owner set` compares the card
  again before it writes and refuses when it changed meanwhile, and changes a card that holds a tab;
  `brain owner pushback on` holds `on` when the card's default cannot be read, and says so, instead of clearing the
  machine's state; a snooze says the default of the day that follows it; `brain owner propose priority.set today` is one
  question from one day to the next; `brain check` and `brain owner check` warn of a priority set in the future (one
  dated tomorrow aside), and `brain check` of one without a valid day.
- `brain owner propose` refuses a value, a `--why` and an `--item` that hold a character a terminal acts on or does not
  show (an escape sequence, a bidirectional or an invisible mark; a line break or a tab too, but in a `--why`; the one
  joiner or selector that Persian and the emojis need passes), and names it: nothing recorded beside the line the owner
  pastes rewrites it on the screen. `--%` alone is refused as a value: PowerShell 7 drops it even between quotes. The
  value and the line stand in Markdown code spans; when bash and PowerShell need a line each, PowerShell's comes first.
  docs/owner.md says where to copy the line from, and that nothing refuses a session's own edit of the card's file,
  which goes through a pull request the owner merges (`wi-brain-owner-commands-security`).
- `brain owner set`, `brain owner pushback` and `brain owner propose` (`brain.owneredit`, `brain.pushback`,
  docs/owner.md, `wi-brain-owner-commands`). `set FIELD VALUE...` changes one field of the owner's card in place, its
  comments and layout kept, and refuses a change that would break the card, bring a secret or, in a constraint, an amount of money, or
  not read back as that one change; naming the priority, or `priority.set today`, confirms it. `pushback on|off|snooze
  [DURATION]` is the push-back's switch for one machine (`$BRAIN_HOME/owner/pushback.json`, no commit), over the card's
  own default; `brain owner show` prints the state that holds. Both are the owner's gestures: the guard and the command
  refuse them in an agent's session, which runs `propose` instead of `set`: the same change, or a line for a section of
  the dossier, asked as a pending decision (accept, edit, reject) and never written; a confidential section and the
  push-back's switch are refused.
  `brain check` warns when the card's priority was set more than 14 days ago. Nothing is injected into a session yet.
  An older engine does not read the new state file.
- `brain owner`: the owner's card and dossier, two formats at version 1 (`brain.owner`, docs/owner.md,
  `wi-brain-owner-format`). The card, `notes/owner/card.yaml` in the personal brain, says what a session knows of its
  owner (level, way of working, priority, push-back, goals, constraints, sources), each field with a reach:
  `everywhere` (an employer's project included), `own` or `personal`. The dossier, one file per section under
  `notes/owner/dossier/`, has 14 frozen section ids, each with its floor class and the Anthropos extension it maps to;
  its reach is `personal`, the sessions of the owner's personal sphere only (`wi-brain-owner-dossier-reach`).
  `brain owner show --reach R` prints what a session there receives, on stderr too: below `personal` no key nor value
  the schema does not know and nothing of the dossier; `brain owner check` tells a section's errors without its
  values, and `brain spec show` (`brain_spec_show` too) refuses both files. No command that reads the dossier prints what a
  confidential section's file holds beyond its id, class, state, number of lines and a valid `home` and `updated`.
  `brain classes --check`, the outbound guard and the generated views hold a section to its own class, not to the store
  that holds its folder. `brain owner check` refuses what breaks a format, an amount of money in a constraint, a class under its floor, a
  confidential section git tracks in clear (a comment alone counts), a file of the dossier's folder that is no section's
  and a secret (nothing of a file that holds one is read); a file whose `section` key names another section is held to
  the stricter floor of the two; `brain owner sections --json` gives the ids, floors and reaches, the dossier's
  included, to a program (contract `owner-sections`). The capability `owner` is core, in every profile. Nothing is
  injected into a session, and no command writes the dossier yet (`brain owner set` changes the card). An older engine
  reads neither file.
- `python -m brain.perfmachine [--day YYYY-MM-DD | --since 7d] [--host HOST] [--top N] [--json]` says what ran when the
  machine was at its highest (`wi-brain-perf-machine-join`, docs/performance.md): the samples of `brain sample --tick`
  joined by time with the exec, events, guards and token ledgers. Each peak of CPU and of committed memory gets a
  one-line label of what ran (suites, sessions, brain commands, other programs): by share for the CPU, by what grew
  against its usual, in GiB, for the memory; « mostly unattributed » when more of it is in no named owner than in all of
  them. With it come the brain runs alive, the sessions, the guard's decisions and the tokens of its hours.
- It also tells load from code for each slow command of the period: its runs on a busy machine (70 % of CPU or more, by
  the samples) against the quiet ones of the same version, and the quiet median against an earlier version's; the runs
  no sample covers are told by `brain perf --engine`'s split, and marked. A missing ledger, or a day of it, a gap
  between samples and a token ledger last written before the peak are said, never shown as 0.
- `brain queue add --blocking` sends « Action needed » or « Permission needed » with the `brain queue done` command that
  closes it, at the level and through the channels a blocking decision uses (`notify: decisions:`). One about a rule or
  a note sends a pointer alone. With no channel configured nothing is sent (`wi-brain-queue-notify-kinds`).
- `brain leftovers file NOTE...` files what a lot's report leaves to no node as proposed items, one per point, through
  `brain item add`: its id or a slug, its first sentence as title, its priority as a proposal, its size and module,
  where it comes from. The plan writes nothing without `--write`. A point with no id at its start and no priority waits
  for `--take`, as does an id with no priority nor size outside a Follow-up or To file heading, a point whose words say
  it is done, one with a priority but no id that names another item, and one that an open or closed item, a branch not
  merged yet or another point says already; the three closest items are shown under each
  ([docs/leftovers.md](docs/leftovers.md), `wi-brain-report-followups`).
- A review's copies and mutants go under `~/.cache/brain-tmp/review-<pr>/<owner>-<repo>/` (docs/review.md, « Copies and
  mutants »), which `brain review stamp --pr` sweeps once the review is recorded; what it keeps (a process works there,
  a `.env`, a database, a git worktree or a clone with work of its own, the stamp's own note) is said with its reason.
  On Windows and macOS, where no process table says who works there, the whole folder stays. `brain tidy` also
  removes a review's clean worktree left detached on the head of a merged or closed PR that no branch holds any more,
  as `gh pr list` says; without gh's answer it stays (`wi-brain-review-scratch-swept`).
- **The seat follows the Claude account in use.** `brain seat set ALIAS --login cli|DIGEST --apply`, in your own
  terminal, keeps a seat's Claude account in `machine.json`, as a sha256 of its id, never the id (without `--apply`, the
  plan); a session then takes the seat of the account it runs on (`BRAIN_SEAT` still wins), and its records, quota
  readings, claims and messages follow; a session whose seat moves keeps the claims it took and the answers to its
  questions, and a claim is released by name from either account of the machine. In a session of the desktop app,
  `brain seat` prints the line to run in your own terminal. Nothing changes until a seat keeps its account this way. An
  account no seat keeps is refused nothing; once your default seat keeps its own, a session's start says such an
  account, once a day, with that line, and `brain doctor` and `brain launch` say it too. `brain seat`, `brain doctor`
  and `brain launch` also say when the account in use is another seat's than the default
  (`wi-brain-seat-account-detect`).
- A session's report says what it did with each item it names, read at zero token: `delivered` (a merged pull request it
  opened, which it closed the item with or whose title ends with it, « … (wi-x) »; in doubt, never), `acted` (a
  `brain item` command wrote it, proven by the line the command prints), `assigned` (its brief names it, or it claimed
  it) or only `mentioned`. The items worked on come first and are never cut; the cut at 20 takes the mentioned ones first
  (`wi-brain-session-item-links`). A write by a sub-agent, one left to the background or a pull request the desktop app
  does not know as merged is not seen.
  - `brain sessions tree` prints each child's items with their role, `brain sessions show` all of them by role, and for
    a session that started others, its children's items. `--json` carries the new keys.
  - `brain tui --detail` and the cockpit's detail: a session lists the items it worked on with their state and pull
    request, and those of the sessions it started, by wave; `o` opens an item. An item lists the sessions that worked on
    it, archived ones included. A session off the panel opens by its id or its name.
  - `sessions/<id>.report.json` gains optional keys, its `v` still 1: `roles` (an item's id to its role), `work` (what
    the roles come from) and, on a pull request the session opened, `items` (the ids it delivers). `items` stays a list
    of ids; a report written by an earlier engine reads as before, but in the detail of a session whose own pull
    request closed an item, as the graph says: that item is delivered there, and the report's others only mentioned.
- `brain review stamp --pr N` in a GitHub repo also posts the stamp on the PR's head as the commit status
  `brain/review` (its counts only), and the merge gate (`brain merge-ready`, `brain ship --run`) reads it when it
  holds no stamp of its own for the head: a PR reviewed on one machine no longer blocks `review` on the merger of
  another. The gate trusts the latest status posted by a login of `config.json` `merge.review_signers` (default: the
  repo's owner); the CI checks, their wait and the train's proof leave the status out
  (`wi-brain-ship-stamps-across-machines`).
- `brain merge-ready` and `brain ship --run`'s gate run the public check themselves on a public repo's PR head when
  this machine holds no valid stamp of it (one made on another machine stays there): in a scratch worktree of the
  head, its commits beyond the base read as text whatever the PR's attributes say (a merge commit's own combined
  patch aside), gitleaks with the base's config, the PR's title and body; green, they stamp it here with the base
  they read against (a PR retargeted to a base that does not hold it is checked again), and a finding blocks with
  the first ones. An LFS file refuses,
  since the scratch reads its pointer only (an attribute file of the head or of a PR's commit whose bytes name
  `filter` and `lfs`, or `encoding`, under any name a checkout may read as `.gitattributes`, or a symbolic link of
  that name, or a pointer as git-lfs's decoder reads one; the files named by `git check-attr --source`, git 2.40,
  and the attribute file itself where git names none or may read it otherwise elsewhere): a file of the head is the
  owner's decision, a stamp made on the merger the message names with its content there (it reads the head's text
  files under 1 MB with their LFS content, and the PR's commits with the pointers only); an LFS object only in the
  PR's history is read by no check, so the PR's branch is rebuilt without it. `brain ship --run`'s sweep removes a
  gate's scratch no live check touched for 30 min. A head without a valid stamp on the merger no longer blocks
  `public` by itself (the owner's choice, 2026-12-22). The public check also scans a tracked symlink as its target's
  text instead of following it, and refuses a history git cannot read instead of reading it as empty
  (`wi-brain-ship-stamps-across-machines`).
- `python -m brain.speccontext <item|words>`: what a brainstorm reads before it recommends anything, at zero token:
  the lessons and the met « Revisit if » triggers on its subject, the backlog's neighbours with what they wait on, the
  features that exist or are promised, the parts of the vision that are data (a missing one is said as a gap) and the
  decisions in force; each row says why it is there, the whole under 200 lines. `brain brief` writes it into the brief
  of an item that is a brainstorm (its title starts with the word, or its id ends with it). It also says which of a
  brainstorm spec's four sections (what the lessons say, the backlog it meets, the vision, how to build it) a spec of
  the item lacks: advice on one line, no finding of `brain check` (`wi-brain-spec-build-path`).
- `start.sh` asks for the Claude login again when it ended, as `brain launch` does: `claude auth status` exits 0 past
  the end too, so the end's date is read (`wi-brain-start-sh-claude-login-ended`).
- `start.sh` says that a server or a container takes a limited GitHub token before `gh`'s browser login, which gives the
  machine the whole account: in its plan, and again just before the browser opens, each time with the line to paste
  (`wi-brain-start-sh-server-login`).
- `brain agenda --ics FILE` writes the owner's tasks as an iCalendar file (RFC 5545 VTODO, the mapping of
  `docs/formats.md`, « Task fields »), for a calendar or a task application to read; `-` prints it. It only reads the
  stores, and nothing comes back from the application. What is confidential or stricter (a project's class floor, the
  items such a project keeps in another one's store, a store's class) is left out and said, and nothing is written while a strict check finds an error in the classes, the
  registry or the scope tree, or a store does not parse. A file that is no export of this command is never replaced, and
  a new one is readable by its owner alone (on Windows, by whoever may read its folder).
  A recurring task keeps its `RRULE` when an application repeats it as `brain task done` does, and always its rule as
  written in `X-BRAIN-EVERY` (`wi-brain-tasks-interop`).
- A session is told when `/tmp` or the home disk passes 70 % of its space or inodes: at its start or resume, and after a
  tool call when it happens meanwhile, once per session, then again past 85 % and 95 %. No model, no process: a stat per
  filesystem, by the hooks already there; the budget watch's hook now starts its Python every ten minutes at the latest.
  `brain doctor`'s line covers the home disk too, and both count as
  `df` does: a disk whose last blocks are root's reads full (`wi-brain-temp-full-alert`).
- `brain tidy --all --apply` is ready to run each hour by itself: README.md (« The temp folders ») gives the registry's
  `schedules:` entry, `tidy-hourly`, which the owner arms with `brain schedule install --apply`. Each apply, by hand or
  by the task, writes what it removed, kept at its last look or failed to remove in `<BRAIN_HOME>/ledger/tidy.log` as it
  happens (three months kept). Just before each removal it looks again: a worktree whose HEAD moved or that a process
  entered, a temp folder written in since the plan, stay. Without `/proc` (Windows, macOS) only a Claude Code session
  started in the worktree is seen, and no temp folder is removed. One repo's error no longer stops the others: a
  `failed` line, exit 1. A worktree also stays with changes `git status` does not show (a file git is told not to look
  at, a rebase in progress), a commit no branch holds or submodules, and git no longer forgets one whose disk may only
  be unmounted. A session's temp folder now waits its 48 idle hours even once its worktree is gone: a pass took the
  evening's notes with the worktree. `brain close --write` alone still takes those of the PR's own worktrees at once
  (`wi-brain-tidy-scheduled`).
- `brain usage --by tree`: each session with its own cost, its sub-agents' and its children's, its tokens, time and failed
  commands, at every level, where `--by family` puts them all in the root (`wi-brain-tui-family-view`, the usage half).
  `--top N` shows the N costliest at each level and sums the others; the roots add up to the window's cost.
- `usage.guard.allow_scope` (config.json, default `machine`: nothing changes): with `account`, one
  `brain usage allow --check NAME` holds on every machine of the brain for the checks that measure the account's quota
  (`critical`, `warn`, `wave_quota`; never `memory`, `sessions` and `brainstorms`, which are what it lifts without
  `--check`, nor `streams`), each until its own end, the same everywhere, 24 hours at most, and `--hours 0` ends it on
  all of them, whichever machine it is typed on; a machine that has read an end, or on which it was typed, keeps it
  (`usage/allow-ended.jsonl`): nothing allowed before it holds there again, whatever becomes of its line, its key or its
  branch, and whichever later line carries it. The lift travels on the seat stream as a line of its own
  (`brain.allow/v1`, contract `allow-line`), signed with the machine's declared key; it names the account of the
  machine's default seat, and a machine of another account ignores it. The command says which machines will see it, or
  why it could not be sent and that it holds on this machine only. The usage guard's texts, `brain usage guard` and the
  guards ledger name the machine a lift came from, its reason and its end. Without a network, a stream or a key, the
  machine's own allow decides as before, and the hook's look is bounded at 5 seconds, git included, a ledger that
  another process holds locked apart. A machine's hook starts one fetch a minute at most. After an end typed elsewhere,
  the first call that looks may still go through: it starts the fetch. The signature proves the machine, not the owner:
  what a carried lift can do is bounded, and the guards refuse `brain usage allow`, and a write that names one of the
  files that say what is lifted, to a session (docs/guards.md, « One lift for the account's machines »). Install this
  engine on every machine before setting the key: an older one does not know it
  (`wi-brain-usage-allow-across-machines`).
- A validated drawing is what a screen is judged against (`brain.drawings`, docs/tests-graph.md). `brain audit` reads
  the `drawing` of each screen sheet of a repo (`screens/*.screen.json`, a trial format) and says which screens name no
  validated drawing, do not list what they have not taken from it, or carry no accepted comparison that still holds,
  the drawing and the files that draw the screen unchanged since
  (check `screen.drawing`, info: on a touched sheet in `brain audit --diff`; ruleset 16). A repo with no such sheet is
  not measured.
- `brain close` and `brain item close` print one line for an item that has a mockup (`props.mockup`) and says neither
  how the delivery compares with it (`props.mockup_compared`) nor what it still misses (`props.mockup_gaps`). The
  software pack's definition of done gains the clause. Nothing is refused.

### Fixes

- The test of the repository's name read from git's files passes with a git older than 2.46 too, where an empty `url =`
  line does not clear the remote's earlier addresses.
- The tests that want a hook silent on stderr no longer fail when Git Bash warns, as it starts, that it could not find
  `/tmp` (seen once on a Windows runner): that exact line is Git Bash's, and any other word on stderr still fails them.
- Three command lines of the README and the guards' page named commands that do not exist (`brain features sync-prs`,
  `brain plan views`, `brain lots`); a test now reads every `brain` command line of the docs and procedures against the
  parser.
- Checks for what had none: every writer of an edge is refused by the one door, with nothing written; an event added
  to the capture hook needs its payload fixture, and a tool is listed with its own or as one that has none yet; the
  hint to split a chained check and push, however they are joined; an optional step of a procedure says it never stops
  it; no test writes CRLF through text mode; no PowerShell script holds a character its reader misreads, a .NET file
  call on a relative path or a `ConvertTo-Json` without `-Depth`.
- `brain item add`, `item set`, `item close`, `brain doctor` and `brain lessons` say in their `--help` what the command
  and each of its arguments do: several were listed by their bare name. No name, default or behaviour changes.
- A night session is denied the other ways to merge, not `gh pr merge` alone: `gh -R ... pr merge` and `gh pr -R ... merge`,
  `gh api` on a pull request's `/merge`, a repo's `/merges` or its main branch, `gh api graphql`, `brain ship`,
  `brain decision answer`, `brain views --pr`, and a `git push` to `main` or `master`. These rules read a command's text,
  and are written so as not to refuse one for the words of its message: some spellings get past them.
- What a night lot's turn leaves running is stopped once the turn has ended, not only when it passes its bound: a tool left
  in the background ran on beside the next lot. It has 630 seconds to end by itself first, so that the jobs the engine
  starts at a session's end (the memory's sync) are not cut, and the digest names the programs stopped. A stack the lot brought
  up stays: on Linux whatever its start command left in a session of its own, on Windows the program of one declared
  `detach: true`, unless that program is a shell or an interpreter (`pwsh`, `python`, `node`), which is stopped with the
  rest. On Linux a program that moved to a session of its own is found by a mark in its environment; on macOS only the
  child's process group is seen.
- A turn that ended is no longer held to its bound by a program it left with its output open.
- A lot interrupted after its session said it was done is not run again, and its PRs are listed.
- A long error or note is searched for secrets before it is cut to fit the digest, not after: half a token matched no
  pattern.
- The night's run refuses a Claude Code session whoever calls it, not from `brain night run --apply` alone.
- Five tests of the plan views (the item chart, the milestone path, their text twins) no longer fail when the suite
  runs under `TERM=linux`: each one that expects glyphs now sets its terminal. `brain` still gives words to that
  console, as intended.
- A pin of `config.json` that looks like an option is no longer passed to git as one when the pinned release is read
  (`brain next`, `brain wave plan`, the alerts). For `engine.pin`, the releases read « not checked », with the reason,
  as for a tag the clone does not hold; one that only the file's history holds is skipped, and an item that it or the
  pin after it brought counts from its done day.
- Four tests of the brain suite pass whichever account runs them, root included: the launch plan's, the read-only
  layer's and the lock check's took an ordinary account for granted.
- In the brain suite, git's background upkeep is off in every repository, the clones included: with a recent git
  (2.56) it could write in a clone after the commit had returned, and a test of `brain tidy`'s temp folders failed.
- `brain record backfill` no longer loses a commit, or a commit's items and ADRs, on a loaded machine: a git lookup
  that did not end within 5 s read as "nothing found". A transcript's lookups now have 120 s each (after three in a row
  that used all of it in one folder, or 15 minutes lost to late ones in the whole run, the usual time again, so that a
  disk gone does not hold the run for hours). One that still does not end leaves its action out whole and its session's
  SR unwritten, for a week at most (an action found later joins the SR), and the report counts both and names the
  lookup: `git too slow: 1 action(s) and 1 session(s) left to the next run (run it again): git show in ...`. The live
  capture has 20 s for a call's lookups, each
  operation of the call its part, and a late one is looked up again in what is left; the branch and the commit HEAD was
  on are read once, before the session moves on. A commit it knows is recorded without the items git was too slow for,
  and the backfill completes it, unless `brain record ar --import` recorded it first; a tag, or a push that prints
  nothing, is recorded by the live capture or never. `ledger/errors.log` says which, and what to do. The lookups a
  session waits on keep their 5 s (`wi-brain-actions-git-timeout`).
- `brain adr new` writes its edges in one pass per layer file, one `adr new` at a time on a store, where it wrote one
  edge at a time: with fifteen `--decides`, Windows once refused the sixth write (OSError 22) and ten edges were
  missing without being named. A layer file is written beside itself, then put in its place in one move, or in place
  when a reader holds it open; what the system or an interrupt cuts short is put back. A refusal that lasts a moment
  is tried again for about two seconds a file, ten in all (putting a cut file back comes on top), and an edge that still
  cannot be written is named with the command that adds it (exit 1, the ADR kept in its log). A `--decides`,
  `--rests-on`, `--revisit-when` or `--affects` given twice is written once; given twice with two values, or beside an
  edges file that does not read, the command stops before the log is written (`wi-brain-adr-new-edges-oserror`).
- An alert about a task or a repo whose name holds a space no longer stops the alerts pass: its key kept the space, the
  history refused it, and the alerts of that pass, sent but not recorded, were sent again (about once an hour with the
  default throttle). A key now writes each run of spaces `-` and stops at 200 characters, in the state already on the
  machine too (`wi-brain-alert-key-spaces`).
- An alert whose last ledger line leaves the two months read is announced as « expired, never resolved », no longer as
  resolved, and one opened in a project's own event file then resolved in the ledger no longer reopens when that line
  leaves (`wi-brain-alerts-ledger-ages-out`).
- While a declared path of a project is missing, or an event file cannot be read, `brain alerts` no longer rings again
  an alert that was sent, then closed on a line of that file, nor `unproven` or `silent` for a task no run of which was
  read: its proofs may be there. A file gone from a declared folder, or a declared folder that is empty, is not seen as
  missing. `unread` names what is left out, and a path that leaves a task out has an alert of its own,
  `events:unreadable:<path>`: `info`, then `warn` after a day, so that a path gone for good with its task is told. What
  is new since still rings, and so does a task whose last run read is too old. A task's `missed` or `unproven` alert
  that a run read late disproves closes, though another declared path is missing for good. An event whose text holds a
  line separator (U+2028) is no longer skipped (`wi-brain-alerts-missing-path-rings`).
- One project's `stacks:` that cannot be read no longer hides the stacks of every other project from `brain alerts`,
  `brain status` and the cockpit: the others are read, the code index too when a stack that was read declares `index:`,
  and the project with the mistake has an alert of its own, `stacks:unreadable`, that says why. A stack name that two
  projects declare does so for both. The commands that start or check a stack still refuse the whole registry
  (`wi-brain-alerts-one-bad-stacks-file`).
- One bad line of a project's own event file no longer stops the alerts pass between its sends and its state, which
  sent every alert of the pass again at the next one: a blank task takes the alert's key as its name, half a surrogate
  pair is written `?`, and a change the history still refuses is said in the pass's lines
  (`wi-brain-alerts-pass-bad-line`).
- An alert that closes and opens again at the same level within the throttle (60 minutes by default) is sent once the
  throttle is over, if it is still open: it was held back and never sent, so the last message said « resolved » for an
  alert that was open. The « resolved » message of an alert that was delivered is no longer held back by the throttle
  either, and an alert that a quiet's sum-up told is said resolved when it closes. An alert that never closed is not
  sent twice when its level falls and rises again within the throttle. A message stamped in the future, after a clock that was set back, holds nothing back. The first pass after the
  upgrade sends once each open alert that an older one had left `throttled` (`wi-brain-alerts-reopened-throttled`).
- `brain alerts` leaves a task of `alerts: tasks:` to the machines its schedule names: one whose schedule of the same
  name has a `machines:` that names other machines rang `no run proven yet` once on every other machine, and stayed open
  there for good. The alert it had open there closes. A task whose runs on the other machine are read here is still
  watched. The machine named must run its own `brain alerts --notify` (docs/alerts.md); `brain schedule list` prints the
  machines of a schedule that is not for this one (`wi-brain-alerts-tasks-machines`).
- A source of `brain alerts` that could not be read no longer closes its alerts: a scheduler that timed out, a stacks
  file gone, an audit that failed, a repo or a declared event path that is not on this machine, or `--quick`, made the
  pass write and announce « resolved » for alerts that were still open, then hold back their return. They stay open as
  the last pass left them, in the pass and in every view, until their source is read again; `brain alerts resolve KEY`
  closes one whose source will not come back. What could not be read is named: `unread` in `brain alerts --json`, « not
  read » in the text, `brain status` and the cockpit. One project's `alerts:` or `notify:` file that is wrong no longer
  stops the pass of the others; a `stacks:` one no longer ends the pass either, and leaves only that project's stacks
  unread (`wi-brain-alerts-one-bad-stacks-file`, `wi-brain-alerts-unread-source-closes`).
- The archive guard no longer holds a finished session for nothing. It judges the worktree the app may remove, not a
  plain folder or a main checkout the session ran in; a wrap-up whose one button is the archive holds no gate (one that
  asks more stays in `brain queue`, and the ledger names it); a note's point about pull requests alone is settled once
  GitHub holds each merged or closed (`wi-brain-archivable-after-merge`).
- The archive guard and the queue no longer miss a closing question in a long transcript whose last part a program
  drives (`claude -p`, an SDK run) when the owner wrote earlier in it: the end of the file alone looked like a
  session that asks no one. More of the file is now read until its end settles the answer. A broken character (half
  of an emoji) in a question no longer empties the queue of every session's questions
  (`wi-brain-archive-asks-review-lows`).
- The archive guard reads a long session's transcript inside its deadline. It holds one record in memory at a time and
  parses only those that may set or clear a question to the owner: a 433 MB transcript, four fifths of it copies of
  the requests sent to the model, takes 0.3 s instead of 13, and 3 s at worst, when its only owner's message is the
  first line. The question it finds is the one a read of the whole file finds
  (`wi-brain-archive-gate-transcript-scaling`).
- `brain decision answer --batch` takes the exact label of an option whose own text carries « (Recommandé) » or
  « (Recommended) »: the marker was dropped from the answer alone, so such a DDR refused its own labels. Two options
  that the marker alone tells apart are refused by their label, where the one without the marker was taken without a
  word, and take their number, a JSON number (`wi-brain-batch-label-marker`).
- A worktree of a repo that sits under a sealed machine path (`classes.stores`, `~/vault`) no longer has its YAML
  files written in clear in `<BRAIN_HOME>/cache/yaml` and `cache/index`: the path was read for the worktree's own
  folder only. A file of a worktree now takes the machine path's class of the same file in the main checkout, the
  stricter of the two, as `brain graph export` already did for a machine path. With such a worktree, delete the folders `<BRAIN_HOME>/cache/yaml` and
  `<BRAIN_HOME>/cache/index` once after the upgrade (`wi-brain-cache-worktree-of-sealed-path`).
- `brain decision answer --captured` (with or without `--no-merge`) commits the DDRs it answered and nothing else. It
  committed every file its `brain refresh` rewrote but the views: the plugin's rendered `hooks.json` and
  `contract.txt`, the generated settings edges. What the refresh rewrote besides the views is now put back, so the
  asking checkout stays clean for the next run. It refuses before anything is written when the running engine is not
  the `engine.pin` its refresh checks, naming the `config.json` it read (`wi-brain-captured-no-merge-scope`).
- `brain decision answer --captured` no longer records an answer whose DDR the default branch removed or renamed. Run
  on the asking branch, which still held the DDR, it committed it there; run elsewhere, or once that branch had merged
  the default one, it said « not on the default branch yet » for ever. The answer is now said once, with its DDR and
  what was answered (exit 1), and its capture retired, the answer kept in the ledger's line
  (`wi-brain-captured-no-merge-scope`).
- `brain render`, `brain sync` and `brain views --write` run in a linked worktree of the brain render the same plugin
  as its main checkout. With `$BRAIN_PERSONAL` set to the main checkout, the worktree's own `config.json` was taken
  for another brain's: the hooks it turns on (the egress guard, the token guard, the read hint) left `hooks.json` and
  the rules left `contract.txt` (`wi-brain-captured-no-merge-scope`).
- `brain close` says where `--write` would record the close: from the repo's main checkout, or from a checkout behind
  origin's default branch (fetched first, ten seconds at most), the plan opens with a WARNING and the commands of the
  way out, as typed. From the main checkout, they record the close in a fresh worktree; when the default branch does not
  hold the item yet, there is no command, and the plan says to merge the pull request that adds it first. In a linked
  worktree that is behind, they merge the default branch into it, then record the close there. `--write` still writes,
  and says what it left there. An item already closed, whose run only tidies, warns of nothing. `--json` has it under
  `checkout` (`wi-brain-close-write-stale-checkout`).
- `brain record ddr --import --dry-run` counts the captured decisions it would write and writes none: it wrote them
  all. `brain record ar --import` and the stamp of a decision (`brain record ddr --id ID ...`) ignored `--dry-run` the
  same way (`wi-brain-ddr-import-dry-run`).
- After a `brain sync`, `brain check` still warns (`doc.stale`) of a doc that names a node removed from the store's hand
  files, until the doc is re-read, unless another store of the registry holds the node: the sync dropped the citation,
  and the warning with it. The view `docs_graph.md` does not change. A node that only moves from a generated file to a
  hand file no longer makes the docs that cite it stale, nor the scout list them as `doc.reread`
  (`wi-brain-doc-stale-removed-node`).
- `brain docgraph validate` refuses a document whose `schema` states a version of thousands of digits, where it
  stopped on a Python error (`wi-brain-docgraph-version-bound`).
- `brain features link|add --code <path>` makes the CodeRef in the repo that has the file, the one of the feature's
  code first: a feature listed by the planning repo and written in the engine's got `code:<planning repo>:...` for a
  path of the engine. A file no checkout has yet (its PR still open) goes to the repo of the feature's code
  (of two, the one that has the most of its folders), or, for a feature with none, to the checkout that has the most
  of them; the feature's own repo keeps the path when it is not cloned here. Both come with a warning that names the
  id made; an explicit `code:<repo>:<path>` is kept as it is (`wi-brain-features-link-repo`).
- `brain features search` reads what a feature's properties hold, no longer their names: `domain`, `repo`, `pr` or
  `merged` matched every feature, or every one a merged pull request had stamped, so that a question such as "which PR
  merged it" found them all. The index is rebuilt at the next read (`wi-brain-features-search-prop-keys`).
- `brain gate` sends a branch behind its base to merge it only when something asks for the merge: a conflict, a file
  both sides changed (`brain merge-ready` refuses such a head) or the push guard's rule on a merge resolved against an
  older base. A branch merely behind, on other files only, passes and is told so; what it had merged before is still
  checked. In the engine's repo, a new step, `contract`, makes the check its CI makes on a pull request: each public
  contract the branch changes and the `Contract:` line that resolves it, read in the commits, else in the open pull
  request's body. It reports and fails nothing: a missing line is in the verdict's second line, after what failed
  (`failed: none; to see: contract: ...`), where any passed step with something to tell now shows. `brain brief`
  names the gate as the step before each push (`wi-brain-gate-before-push`).
- `git merge-tree` passes in the checkout that holds config.json: it changes no file of it and moves no ref
  (`wi-brain-guard-floor-misreads-edits`).
- The commit and push guards ask far less of a loaded machine. The checkout a folder is in and its main one are read
  from the file system when the shape of its `.git` leaves no doubt (a plain checkout, a linked worktree), and asked of
  git for any other: the guard of a commit in a public repo starts 14 git runs where it started 131, the guard of a new
  branch's push 32 where it started 122, and a registry's project that is not on the machine starts none
  (`wi-brain-guard-push-deadline-under-load`).
- A program the engine stops at its timeout leaves nothing running on Windows, when it is a format's check, a command
  probe, a night lot's session or the CBM code index server; one thing stays, the program (no shell nor interpreter) of
  a stack the lot brought up that the registry declares `detach: true`, with what it started. `taskkill /T` ends one
  process after another, so a parent whose child just ended could start a new one that the kill never saw. Each of the
  four now starts suspended in a job object of its own and is ended with it in one call (`brain.proctree`), or, beside
  such a stack, one process after another, the job looked at again for new ones; a machine that refuses the job keeps
  `taskkill`. On Linux and macOS the CBM server's children are now stopped with it too
  (`wi-brain-kill-tree-job-object`).
- The pull of the engine's clone (`brain refresh`, `brain release apply`), `brain projects clone`, `brain ship` and the
  targeted tests (`brain test --verdict`) stop a program at its timeout with everything it started, in one call, as the
  engine's other timeouts do since `wi-brain-kill-tree-job-object`: a job object on Windows, where `taskkill` could miss
  a process started during the kill. On Linux, a program that had left the child's process group is now stopped too
  (`wi-brain-kill-tree-other-callers`).
- A clone made by `brain launch --apply` gets the pre-push hook at once, and a checkout of the machine without it is to do,
  with `brain prepush install`: « settled » was said with neither. When the brain's own installer has still to set up the
  engine's clone, the step gives its lines (`wi-brain-launch-clone-hooks`).
- `brain prepush install` leaves a pre-push hook that is a program or a text of another encoding as another tool's, and
  writes its own again when git would skip it, not executable (`wi-brain-launch-clone-hooks`).
- `brain launch` says when the machine's GitHub token does not read one of the machine's own private repos, and names it
  as a gesture left (add it to the token's list on GitHub); a clone or a pull failed later. A repo renamed on GitHub is
  found by its new name, never counted as another's (`wi-brain-launch-token-covers`,
  `wi-brain-launch-token-review-lows`).
- The line that `brain launch` and `preflight.sh` print for the GitHub token no longer opens a browser login to the
  whole account when the paste is empty: it asks again, showing nothing, until it gets a fine-grained token
  (`github_pat_`), then says which login is in place, read from GitHub's answer. A machine where that line showed a code
  or opened a browser page holds an account-wide login: paste a fine-grained token there
  ([`docs/launch.md`](docs/launch.md), « The GitHub token », `wi-brain-launch-token-empty-paste`).
- `brain_spec_show` of `brain mcp serve`, and `brain spec show` by an id: a Doc id's path and a node's anchor stay
  inside the project, and so does a relative path that goes through a link. A full path (with its drive on Windows) or
  one with a `..` part, typed after `brain spec show`, opens as it did (`wi-brain-mcp-doc-path-in-root`).
- `brain merge-check` tells a node field both main and the branch changed from one the resolution lost: a group of its
  own, « check it by eye », that fails nothing (exit 0; `--json` keeps its row in `lost`, marked `both`). `brain gate`
  and `brain merge-ready` read it the same way: they say how many there are, name the first ones and stop on none, and
  `brain ship` says so in the reason of the merge. What main alone changed still fails them all: a field, and inside a
  field both changed, a list's entry or a mapping's key that the result does not hold (marked `mains`)
  (`wi-brain-merge-check-both-changed`, `wi-brain-mergeready-loses`).
- `brain merge-check` reads the merge commit beside the head: a field both sides changed whose merge holds the merge
  base's value again is lost, and a field the merge kept as main has it, moved on to a new value by a later commit of
  the branch, is to check by eye, where it was said lost and its push refused; it stays lost when that commit goes back
  to the value before main's change, or does not keep what main did in a list, a mapping, a text of several parts, or a
  text that main wrote where there was none or only added words to (docs/merge-driver.md). An entry main alone added to
  a list is lost when the branch wrote the field as a text that does not name it; two rewordings of one entry joined in
  a new one, a base's text that became an entry, a date the merge driver wrote again with quotes are no loss. A node
  whose `props` is no mapping, or a date that does not exist, no longer ends the check in a traceback
  (`wi-brain-merge-check-both-lows`).
- `brain refresh` keeps the merge driver's mark of views it does not write: all in a main checkout it only checks,
  all when the project that owns the root is not in its scope, the audit's (`brain audit --write` clears it),
  a public reference page's (`brain reference --write`) and a view held back because a project is not on this
  machine; it names each with its command. `brain collisions` counts the merge driver's files as any other in a repo
  whose git config does not define the driver, and a renamed file by both its names
  (`wi-brain-mergedriver-review-lows`).
- On Linux, a program that cleared its environment (`env -i`, a test runner that starts from an empty one) no longer
  outlives the night lot, the check or the test run that was stopped at its bound or interrupted: it is found below the
  program that started it, while that one runs. There, a stack that a lot brings up says that it outlives the lot, and
  stays with all it starts (on Windows, only one declared `detach: true` whose program is no shell nor interpreter: that
  program, while it runs, and what runs below it). A program whose environment cannot be read (another user's, or one
  that wrote its title over it) may be either: it is not stopped, and the night's digest names it, « left running, not
  stopped » (`wi-brain-night-bounds-review-lows`).
- The night queue keeps both edits when two writers change it at once: `brain night add` and `remove`, and the run that
  takes a finished lot out, each edit `night/queue.json` under a lock (`locks/night-queue.lock`). A lot queued again
  with another brief while it runs stays queued. A queue another writer holds for 30 s is said, tried again at the end
  of the night, and named in the digest if it still could not be edited; where no lock can be trusted (a `BRAIN_HOME`
  on a network share), it is edited as before, with a warning (`wi-brain-night-concurrency-fixes`).
- A night that meets the account's usage limit stops for the `quota`, and one that finds Claude Code's login ended stops
  `blocked` and says who logs in: neither is a failed lot any more, and the lot stays queued. A session that wrote its
  result before the limit cut its last words is done: its PRs are gated, and the night stops there.
- `brain usage guard` and the refusal of a session past the cap say how many headless sessions run beside those the
  desktop app shows: a `claude -p` or SDK session running now, and the lot a night is running. The cap
  (`usage.guard.sessions`) does not count them: no start that passed is refused.
- A night's session no longer merges through the engine, whatever the text of its call: the night sets
  `BRAIN_AGENT_SESSION=night` for each session it runs, and under it `brain ship PR`, `brain ship --run` and its trains,
  `brain views --pr` (but `--no-merge`, which the denied commands still stop when it is written after `--pr`),
  `brain decision answer` (an ID, `--batch`, `--captured`), `brain queue done` and an answer written by
  `brain record ddr`, or its `--import`, refuse. The rules that deny a session these commands read their text, and a
  variable, an alias, a script or an option in an unforeseen place got past them. While the night runs, a session that
  cleared the variable is still known on Linux and Windows, by the run above it. A stack that a lot brings up does not
  carry the variable. `git push`, `gh` and `curl` stay out of the engine's reach (`wi-brain-night-session-marker`).
- The denied commands of a night's session do not refuse `brain --project X journal add 'we ship the reader'
  --date 2026-12-24` for the words of its text, nor a command because its program lies in a folder named `brain`.
- `brain tidy` keeps a worktree that the night queue names. Its lot has not run, so its branch has no commit of its own
  and read as merged: once the session that prepared it was archived, the worktree went. A queue that cannot be read
  keeps every worktree (`wi-brain-night-task-fit`).
- A night session starts with `gh pr merge` denied, in Bash and in PowerShell, whatever its permission mode: the night's
  own gate merges.
- The digest of a night that never ended says so in its first line (« NOT ENDED »), where it said « ran to its end ».
  It is now written before each turn and before a lot's PRs are gated, the lot in flight listed, so that a night killed
  outright leaves what it was doing and the PRs no gate saw.
- A message the outbox keeps for a project that left the registry no longer waits for good without a word: each try is
  counted, says that no such project is loaded, and the message is given up after 12 tries or 7 days, as any other.
  Under an alias, or after a merge, it leaves with the project's new id, unless a newer message of its key did. A registry that does not load gives nothing up
  (`wi-brain-notify-outbox-unknown-project`).
- `brain notify send --help` and `docs/alerts.md` say what its exit code means: 1 when every channel failed or is not
  set up, 0 when one delivered and also when nothing was due (no route, held by a quiet, throttled, off). The help said
  1 when nothing was delivered (`wi-brain-notify-send-exit-code`).
- On Windows, a project whose production checkout is on another drive than its root no longer ends `brain next --all`
  and `--scope` in a traceback: its merged items are said not read, and every project is listed. The search of the
  engine's checkout in the registry takes that folder as declared and reads the other projects: it raised, the check of
  the engine's releases was then left out, and an unreleased engine change counted as met
  (`wi-brain-other-drive-production-traceback`).
- `brain wave plan`, `brain wave propose`, `brain next` and `brain next --all` no longer count a life item done once a
  pull request naming it merged: an item that takes the owner's clause stays open, and what depends on it still waits,
  as `brain wave close-merged` already left it. The plan lists it with the owner's command (« merged, left to its
  owner, open »; `--json`: `merged.owner`). When the typology catalog cannot be read, `brain next` goes on with the
  merged items counted open and says so (stderr; `--json`: the new key `errors`), and `brain wave plan` and `propose`
  stop with the reason. `brain next` says a bad entry in the project's `repos:` in `errors` too
  (`wi-brain-overlay-owner-items`).
- `brain decision view`, `pending` and `batch`, the questions `batch` gives the question tool, the cockpit's details and
  dialogs and the command that `brain queue apply` asks to confirm write a character a terminal acts on or does not show
  (an escape sequence, a bidirectional or an invisible mark) as its code (`[U+001B]`) instead of sending it to the
  terminal, whatever command recorded the decision (`brain.termtext`). The `--json` of `pending` and `batch` keeps the
  character (a control character in JSON's own escape, `\u001b`), except in the questions `batch` gives the question
  tool. The records keep what was written, and a queue page without such a character does not change
  (`wi-brain-owner-commands-security`).
- A blocking decision, action or permission about a rule or a note is no longer lost when its channel is down, nor kept
  for good by a quiet: its notification names no project, and no pass took it. The project that asked is now kept beside
  it on the machine, so the alerts pass sends it again, gives it up as any other message, and sums it up when the quiet
  ends, in a message of its own that still names no project. The sum-up of a quiet also leaves with a pass of one
  project whose channel another project declares, and a pass run with `$BRAIN_NOTIFY` `off` or `dry-run` no longer
  drops it (`wi-brain-pointer-message-never-sent`).
- A premise on a node of another store of the registry is evaluated there: `brain decision premise add` took it, then
  its trigger read unknown for good, or was not listed at all (`rests_on` an Assumption or a Setting), so the decision
  looked watched and its question was never asked. A node no store on this machine holds stays unknown, and the
  evidence names the projects that are not here. Of a node of the personal sphere, the records of a project outside it
  get only its id and whether the premise's condition is met: its status, value and text are not written there. The next
  `brain sync` may file a revisit question for a premise that was met all along
  (`wi-brain-premise-cross-store-unknown`).
- A premise that rests on a masked Setting reads unknown: the mask was compared as if it were the value, and a revisit
  question filed. A measure of a node's prop that is no number no longer prints its text.
- `brain brief` and the Milestones tab's Tree take a prerequisite as `brain next` does: read in the store of the
  registry that holds it, and an engine change met only once the release the brain pins holds it. The brief says under
  « Check » which prerequisites are still open, and which wait for a release, with their pull request; its subgraph
  describes a node another store holds instead of « not in this store ». An open item's row in the Tree says what it
  waits on (« after wi-x »); it is read again when the project's own files change. What could not be read is said, in
  the brief and in the Tree's heading. The cockpit's Frontier, `brain resume`, `brain collisions` and the generated
  `plan_graph.md` still read their own store alone (`wi-brain-prerequisites-read-alike`).
- The public check's stamp says which commits it read, and the merge gate takes it only when they hold every commit of
  the PR beyond its base. `brain check --public --history` reads the commits beyond the remote's default branch,
  pushed or not: on a head already pushed it read none and stamped it green all the same, and on a head `brain ship`
  had caught up it read the merge commit alone. A stamp that does not say its range no longer answers the gate, which
  runs the check itself. A finding in a commit pushed earlier now refuses the branch's next push too, and `brain gate`
  says to make the branch again without it. Two clones get no stamp, the check saying the way out: a shallow one (`git
  fetch --unshallow`), and one where the remote's default branch is unknown (`git remote set-branches --add origin
  main && git fetch origin`). When git does not answer about a stamp's base, that stamp does not count either: the gate
  runs the check itself (`wi-brain-public-stamp-says-its-range`).
- A notification held by a quiet while a pass, or `brain quiet`, sends the sum-up is no longer lost: only what was
  summed up is taken off the held messages, and the rest waits for the next sum-up. When what was summed up cannot be
  taken off the held file, the pass says so in its lines, goes on, and the next one sends the sum-up again; before, the
  pass stopped there. A held text that holds a line separator (U+2028) is no longer dropped. Of an alert, the sum-up no
  longer says anything older than a message about it that left during the quiet, and when it is too long it names the
  alerts still open first (`wi-brain-quiet-held-race`).
- Two hints named a command the engine then refused (`wi-brain-refused-advice`). The line `ledger/errors.log` keeps for
  a tag, or a push without output, that git was too slow to confirm gives `brain record ar` with the `--repo` the record
  needs: the checkout's, or `OWNER/NAME` to fill in when only git could say it. `brain features link --code` now works
  for a feature with no `repo`: it refused every path, `code:<repo>:<path>` included, the form its own message asked
  for. A short path goes to the project's repo that has the file, else to the likeliest one, with a warning.
- `brain retro` no longer counts the close procedure's own pushes as rework: in a pull request of the repo that holds
  the item's store, a push whose every commit touches only the project's stores and journals (the item ticked, the
  retro, a lesson) is left out, so the friction of an item without rework can reach 0. A mixed commit, a merge of
  main, an empty commit and a push whose commits this checkout does not hold still count
  (`wi-brain-retro-own-pushes`).
- A dead reference in an old entry of a decision log is no longer a P0 of `brain audit`, and the scout no longer blocks
  a change on it: an entry is never rewritten, so a change that moved a file an old decision names could not pass. The
  finding stays, as info. It covers the dated entries of the logs a project declares (`decisions:` in `projects.yaml`,
  else `notes/decisions.md`): a `##` heading that starts with a day, or with `ADR-n` or `SDR-n` and holds one; and the
  files `adr-<day>...md` and `sdr-<day>...md` of a log's own folder: not a log's preamble, nor any other page. A dead
  reference that a change itself writes in an entry still blocks it, unless the file was there before the change.
  Ruleset 15 (`wi-brain-scout-dead-ref-append-only`).
- A project under a class floor (`classes: {floor: sealed}`) whose root is in no git checkout no longer has its store
  written in clear in `<BRAIN_HOME>/cache/yaml` and `cache/index`. The floor was looked up by git checkout only, so the
  project's titles and texts were cached as private ones. The floor now holds the files under the project's root and
  under each of its stores, and a glob of `classes.stores` (`records/ddr/**`) is read from that root as from a repo's.
  With such a project, delete the folders `<BRAIN_HOME>/cache/yaml` and `<BRAIN_HOME>/cache/index` once after the
  upgrade: the engine removes the old copy of a file only when it reads that file again. It costs one slower read
  (`wi-brain-sealed-caches-without-git`).
- `docs/stacks.md` says which commands stop on a mistake under a stack's `index` (`brain health --all` and `brain
  health code-index` do), and tests hold its defaults and the sub-keys of `health` and `placement` to the engine's
  (`wi-brain-stacks-page-lows`).
- The commands that edit the graph, the journal, the decision log, the specs' answer tables and the session and decision
  records replace a file in one step: each emptied it before writing it, so a full disk, a kill or an interrupt there
  left half a file, whose content might be in no commit. (An action's record is still a line added to its file;
  `brain wave rename` and the generated layers are written as before.) The new text goes to a temporary file beside it,
  synced, then moved over it: cut anywhere, the old file is whole. It keeps its mode, its group and its line ends, and a
  symbolic link is written through. Where the file cannot be replaced, as on Windows while another program holds it
  open, and for a decision's record already there, it is written in place as before, and its old content put back if an
  error or an interrupt cuts that write (a kill still can leave half of it). A disk with no room for a second copy of
  the file now stops the write with an error, the old file whole (`wi-brain-store-writes-atomic`).
- `brain tidy` starts no command that a repository found in a temp folder names. A repository's own config can: its
  `git status` runs a `filter.<x>.clean`, a partial clone fetches what it lacks by `core.sshCommand`, so a pass that
  asks git there, as this release's does (0.12.1 asked git nothing about the temp folders it swept), could run the
  command of an archive unpacked with a made-up `.git`. The config is read as data first, and the folder stays, its
  reason naming the key, when it sets one that no ordinary clone has, or is another folder's; nothing is ever fetched,
  and each submodule is asked the same way. A listed worktree whose `.git` is no longer the one its repository made
  stays too, and `brain review stamp --pr` removes the worktrees of the repository it stamps only
  (`wi-brain-tidy-git-config-trust`).
- `brain tidy --apply` no longer removes the temp folder of a live session that has no child process (a plain `claude`):
  at once when its start folder was gone, else after 48 idle hours. Claude Code's own record of its running processes
  names the session; a process without a record keeps every session folder of the folder it was started in. A session's
  folder or a lot's copy that holds a `.env`, a key, a database, a git worktree or a clone with work its
  remotes do not have stays too, named in the plan (`wi-brain-tidy-live-scratchpad`).
- `brain tidy --json` lists the temp folders `--apply` would remove, and those it keeps, as the last entry of its list, in
  the shape of the others: it said nothing of them. The README says which folders go, any folder idle for 48 h under
  `~/.cache/brain-tmp` among them (`wi-brain-tidy-temp-plan-silent`).
- A test of the cockpit's tabs no longer fails now and then on « No screens on stack » (six Windows CI runs, about 30
  minutes a rerun): a row highlighted once the test had closed the screens is dropped, as the detail's reads already
  were, and a test makes the race happen each time. `brain tui` itself never met it (`wi-brain-tui-tabs-flaky`).
- The night's digest no longer says that a pull request was never gated when the night was stopped in the middle of its gate:
  it says that the gate had started, and to look whether it merged (`wi-brain-unattended-review-lows`).
- A stalled child whose folder cannot be entered is said (« cannot be entered: permission denied »), where it read as a
  folder with no work left.
- Without the desktop app, the usage governor no longer counts a night's session both among the sessions running and beside
  them.
- The README names the night's stops for a usage limit and an ended login, the lock of its queue, the level of a stalled
  child whose work is only in its folder, the `green-pr` alert and `brain queue add --blocking`.
- `brain tidy`, `brain refresh` and `brain close` remove a finished worktree whose ignored files a command can all
  rebuild: a virtual environment of any name (its `pyvenv.cfg` says it is one), `node_modules`, more tools' caches. An
  environment is searched first: a `.env`, a key, a database or a repository in it keeps the worktree and is named, where
  `.venv/.env` went without a word. A build folder (`build`, `dist`, `target`) still keeps it: hand-made files lie there
  (`wi-brain-worktree-rebuildable-ignored`).
- `brain adr new` names the copy of an edges file that an earlier run left behind when it was killed
  (`edges/.work.yaml.<pid>.tmp`), and removes it only when the layer already holds all of it. It writes in place when
  the edges folder takes no new file, says when the trouble is the temporary folder's, takes away a new layer that was
  cut short instead of leaving it empty, and never brings back an edge that another writer removed while the file
  could not be opened (`wi-brain-writers-review-lows`).
- `brain record backfill`: when git does not name a repo in time, the repo's own files do, so that one that never
  answers does not hold back another repo's commit that the live hook recorded without its items. Such a commit waits
  for a checkout that may hold it, and none is recorded without its items because git was slow. An action already
  recorded is not counted as left to the next run.
- The capture hook, on a slow machine, records more of the tags and pushes of a call that has many. One that is late
  puts off those like it in the same folder; they are then looked up with four seconds each at least while time
  remains, and git is asked for a repo's name once. Of twelve tags at two seconds a lookup, none was recorded; eight
  are now. A commit made in a folder of the repo is captured with its items and its ADRs, which were looked for under
  that folder only.
- When git is too slow to name a repo, the capture hook applies the `insteadOf` of the user's git configuration (and of
  the files it includes) to what the repo's own files say, and gives no name when it may be another one.
- `brain decision answer --batch`: two options that the marker alone tells apart are refused when their label holds a
  comma too, and in an answer that joins several labels: the answer is never read as other, smaller options. A blank
  answer names no option.

### Changes

- The brain command's code and tests lose 17 unused imports, unused variables and f-strings without a placeholder;
  nothing changes in what they do.
- The engine's CI (`.github/workflows/ci.yml`) cancels the run of a pull request's head as soon as a push replaces it:
  such runs held the queue of the pull requests waiting to merge. A run of `main` or of a tag is never cancelled, and
  the merge gate reads the new head's checks only (`wi-brain-ci-cancel-superseded`).
- A code index 500 commits or more behind its branch is an alert at `warn`; it stayed at `info` however old it was. A
  project's `alerts: levels: {code-index: ...}` still replaces the level. docs/code-index.md says how to declare
  `brain index --stale` every night (`wi-brain-code-index-refresh`).
- `brain features search` takes any word of the text, a prefix each and accents folded, where it asked for every one: a
  question typed as a sentence found nothing. Best first: the feature whose id or title it is, one whose id the text
  holds, those with every word, then by BM25, a word of the id or the title counting twice. Beside a longer word, a
  one-letter one only ranks. The name of an edge's type (`implemented_by`) is no longer a word of the feature. An
  SQLite without FTS5 follows the same rule. On 24 questions written before any ranking was seen, 16 in English and 8
  in French, the right feature is among the first five for 12, against none; an id typed whole always comes first,
  against four times in five. The index in `<BRAIN_HOME>/features` is rebuilt at the next read
  (`wi-brain-features-search-or`).
- Every line the preflight and `brain launch` print to paste works as it is or refuses: each home install is one line,
  git's identity is asked for instead of shown as an example, the seat's example (`@ACCOUNT`) is no alias, and the
  engine's clone no longer makes git warn that the tag « is not a commit ». The launch's `left` line counts what is to
  do, and names apart what failed and what did not answer (`wi-brain-launch-gesture-lines`).
- `brain launch` no longer says `done` for a GitHub login wider than the machine: an account's login, a token that reads
  private repos other than the machine's (how many is said, never which) or one with no expiry is a gesture left. It
  holds where the recipe says `github: token`, and now on a Linux machine whose recipe says nothing: such a machine,
  settled before, may show this step as `todo` again. Cut the token's list on GitHub, declare the `projects` the machine
  does hold, or say `github: login` on a Linux PC of your own. When GitHub does not answer, the step is `unknown`. The
  clones no longer wait for a login that works ([`docs/launch.md`](docs/launch.md), « A login wider than the machine »,
  `wi-brain-launch-token-reach`).
- The SessionStart health report no longer names a watched stack or an alerts pass that a project of the personal
  sphere declares, unless the session works in that project: it says how many of those stacks are down, and that the
  pass is silent; in the owner's terminal, `brain health` says which stacks, and `brain schedule list` which pass
  (`wi-brain-life-agenda`).
- A session in a linked worktree of a repo that holds several registered projects now works on the nested project its
  folder is in, as in the main checkout, for the workspace banner and these reports; it was the project at the repo's
  root (`wi-brain-life-agenda`).
- `brain check --all` reports what no reader sees in `config.json`, `projects.yaml` and `scopes.yaml`: a key written
  twice, an empty `classes:`, a class floor under another key (each a note, an error in strict mode), a scope tree that
  is named and missing (an error). A registered store that holds nodes and no `schema.yaml` is said unchecked where it
  was « no store, skipped » (a note, an error in strict mode) (`wi-brain-life-review-follow-ups`).
- `brain item add` writes the milestone the signals suggest for a new open item as its proposal
  (`props.milestone_proposed`, `props.milestone_reason`), as it does its priority, where it only printed the command
  that keeps it. The item is attached to nothing: the owner validates with `brain milestone apply --only ID --write`,
  or gives another (`--set ID=MS`). A proposal or a milestone given at creation is kept, and an item no signal places
  is said to have none. Such a proposal is a guess from the item's first links: `brain milestone suggest --write` moves
  it to what the signals say now, or clears it when they say nothing any more, and `brain milestone add --item ID` moves
  it to the milestone asked for. `brain milestone apply --write` clears it without attaching anything once the item is
  placed or closed, or its milestone no longer pending. A proposal that was given is still never touched, and typing the
  same one again (`brain item set ID milestone_proposed=MS`) gives it.
- `brain milestone add`, run again once the owner chose something else than the creation, takes back the proposals of
  its first run.
- `brain milestone suggest` no longer takes a section number of one spec for the same number of another: a theme like
  `3.2` groups the items of one spec, and those with no spec among themselves; a word is one theme everywhere
  (`wi-brain-milestone-at-creation`).
- The public guard can read the text a session writes to a public repo, not only its files (`public:message`,
  `brain.publictext`, docs/guards.md, `wi-brain-owner-name-in-public`). It is off by default, so nothing that passed is
  refused: the owner turns it on with `"message_guard": true` in config.json's `public`, once every machine runs an
  engine that knows the key. Then a `git commit`, `commit-tree`, `merge`, `tag` or `notes` message, and a `gh pr`,
  `gh issue`, `gh release`, `gh label`, `gh repo edit` or `gh api` title, body, comment, notes, description, home
  page or a label's new name, that holds the owner's name or another denied term, an e-mail address, a home folder or
  a secret is refused in the call that writes it, and so is a private id in a git message (a pull request's `Contract:`
  line has to name its ADR). The text is read wherever the call takes it from: the words, a variable, `$(...)`, a pipe,
  a heredoc, a here-string, a file, also one the same call writes, in Bash and PowerShell; the repo is the one gh writes
  to (a URL, `-R`, `GH_REPO`, else the checkout's; any public one when it cannot be known). A literal replacement the
  call makes is made here too (`sed 's/A/B/'`, `-replace`), so a call that takes the name out passes. When the source
  cannot be known, the texts of the call it may be are read (its heredocs, what it gave the program) and the refusal
  says so; docs/guards.md lists what is not read (an editor, a script's output, a loop's, an alias, ...).
  A commit message was read only before the push, when changing it takes making the commit again, and a pull request's
  text only before the merge, once published. A brain without `public.repos` checks nothing; the owner lifts it with
  `BRAIN_GUARD_ALLOW=public:message`.
- `brain check --public` refuses the files of the owner's new formats, `notes/owner/card.*` and `notes/owner/dossier/`,
  which no release before this one knew.
- The guards read regular files only: a FIFO or a device a command names blocked them past their deadline, which let
  the call through. A file of more than a million characters is not read at all, as before (but for the conflict
  markers of an untracked file, looked for whatever its size).
- The merge gate's wait for a CI check still running on a PR's head (`brain merge-ready`, `brain ship --run`)
  defaults to 2700 s instead of 600 s: the engine's Windows jobs take 20 to 35 min, and the first train refused an
  engine PR for that alone. `config.json` `merge.ci_wait_seconds` still sets it; a green or failed CI answers at
  once (`wi-brain-ship-ci-wait-engine`).
- A child session that stopped for 3 hours or more with commits or files that are nowhere but in its folder is an alert
  at level `error`, sent once through the channels to which the brain's own project routes `error` (projects.yaml
  `notify: levels:`, the phone's for example; without a route nothing is sent); it was a `warn`, which a route for
  `error` and `critical` alone never sends. Stopped with its work pushed it stays a `warn`, and a child whose turn ended
  stays an `info`. A pass that cannot read the folder or the transcript keeps the alert as it was last known, so a slow
  disk neither closes it nor rings again. A child whose repo's path holds a space is no longer missed.
  `levels: {child: warn}` in the `alerts:` of the brain's own project, the only one that carries these alerts, puts
  every one of them at `warn`, a child whose turn ended included (`wi-brain-stalled-lot-reach`).
- `brain sync` and `brain features sync` on a branch other than the default one, or on a detached HEAD, leave each
  feature's status, `status_pr` and `status_merged` as they are, and say so in one line: every open branch stamped
  them, and its merge met main's own stamps. The default branch's writer still writes them: `brain views --pr` (or
  `--write`, while HEAD is at that branch's tip), and `brain sync` on the default branch. A store with no remote takes
  main, else master, as the default branch; a checkout where none is found, or outside git, writes them as before
  (`wi-brain-sync-branch-feature-stamps`).
- `brain ship --run` tests faster (`wi-brain-train-parallel-proof`):
  - The full suite is not run again on a tree just tested whole. When a train's proof, or a PR's own checks, widened to
    every test module and passed, and the merge commit has that very tree, the batch is green by that proof and its
    line says so. A proof of a part of the suite, or another tree, runs the full suite as before. Each proof of the
    engine's trains had widened to the whole suite, which then ran once more.
  - Its test runs go on several processes when the brain's venv has pytest-xdist (`pip install pytest-xdist` there;
    without it, one process, said once): half the logical processors, 8 at most, taken from the machine's test pool
    (as few as half of them on a busy machine, and one when not even that is free within five minutes). The engine's
    suite takes 6 to 10 minutes on 8 processes of a 16-thread machine, by what else it runs, about 25 on one. A run red
    on several processes runs once more on one, in a worktree of its own, and that run decides.
  - Each step is written as it ends when the output goes to a file or a pipe, instead of all at the end. A reader that
    leaves (`| head`) no longer stops the merger between a merge and its record.

## 0.12.1 — 2026-12-23 — wave s17: Linux servers without a desktop (the systemd-creds keystore, a bare python3, uv's Python), a merger per repo, brain next --all, claims that stop double work, post-quantum reseal

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then `brain release apply` instead. Until then the
   commands this release adds are not there (`brain launch`, `brain next --all` and `--scope`, `brain release
   status`'s freshness, `brain vault reseal --pq`), and a Linux without a desktop keyring still needs its keystore
   chosen by hand. Do it on every machine, and in the brain's CI, before any optional key of this release is written
   (below), `merge.repos` above all: an older engine notes the key outside CI and refuses it in CI, and keeps reading
   `merge.merger`, so two machines could merge one repo.
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered: until then a session keeps
   the old shell prefilters. `tokenguard.sh` leaves open the Read and Grep gaps this release closes, and `guard.sh`
   does not send a `systemd-creds` command to the guard, so its new refusal is not in force there. The guard's Python
   checks, the tool paths among them, apply as soon as the engine is installed.
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`); by hand,
   `brain check --public --history` in a checkout they skipped, before its next push.

Nothing to run for the rest. The optional keys of this release (`merge.repos.<owner/name>.merger`, a host's recipe
under `hosts.<machine>`, both under ### Added) are each off until you write them. Two protections refuse what 0.12.0
let through, and the owner chose to ship them in this patch (2026-12-23): `brain graph export` refuses a store of
the personal sphere unless `--personal` is passed, which an agent's session cannot pass (### Changes); and with
claims on, a second open PR for one item is refused at `gh pr create` and blocked by `brain merge-ready` (### Added,
« Two machines no longer build the same item unseen »).

### Added

- The items that just became free to start: `brain next`, `brain next --all` and the alerts pass (source `ready`, level
  info, never with `--quick`) announce a startable item whose last prerequisite was met in the last 3 days, in a wave or
  in none (`brain.ready`, docs/next-all.md « Ready », `wi-brain-dependency-ready-alert`). `brain next --json` gains
  `ready` and `gate`.
- A prerequisite merged in the engine is met only once the release `config.json` pins holds it, for `brain next` and
  `brain wave plan` too: the row says « merged in brain #470, not in the pinned release ». An item of the engine itself
  stays free at the merge (`brain.releasedeps`). Read from git in the engine's clone; off without a pin, and said when
  there is no clone here or git fails. `brain wave plan --json` gains `unreleased` and `gate`.
- `brain launch`, stage 2 of a launch (`brain.launch`, docs/launch.md, `wi-brain-launch-recipe`): it settles the
  machine it runs on from its recipe, step by step, each read from the machine. The plan changes nothing: your gestures
  in order with their exact commands (the lingering session, the GitHub login or limited token, the engine and its
  plugin, git's identity, the seat, the notification topic), each skipped once done; then what the brain does (the
  profile, the clones, the schedules, the projects' own install commands) and the checks (the rules a session starts
  with, `brain doctor`). `--apply` is yours, in your own terminal (refused in an agent's session, a floor gesture of the
  automation catalogue): it does the brain's steps, then reads everything again. A cut run is resumed by the next one, a
  second run changes nothing. `--json` is a `lifecycle.report/v1` document; `brain queue`, on that machine, lists the
  gestures the last apply left. The GitHub token is typed into `gh`, and the command does not read, store or print
  it; a credential written in the registry's `origin` URL is still copied into each clone's, as `brain projects clone`
  does (docs/launch.md says how to take it out first).
- The recipe, in `config.json` `hosts.<machine>` beside `repos_root`: `profile`, `projects`, `harnesses`, `schedules`,
  `github`, `item` and `install` (a project's own command, its plan and what it prints once done), each optional, checked
  by `brain config --check`. `projects` narrows `brain projects clone` to what the machine holds; `schedules: false` takes
  a machine out of the registry's schedules; `profile` stands in for `tier` there. An engine before this version refuses
  these keys in CI (a note elsewhere): write them once every machine and your brain's CI run it.
- `lifecycle.report/v1`: the one JSON document a brick's lifecycle verb prints (`status`, `install`, `update`, `verify`,
  `rollback`, `uninstall`), with its three exit codes (0 done, 1 failed, 2 refused), in the contract registry
  (`lifecycle-report`, docs/lifecycle.md, `brain.lifecycle`, `wi-brain-lifecycle-report-format`). A step that did not run
  has `ok: null` and says why; a run that passed without it is `partial`. A reader ignores a key it does not know and
  refuses a higher `v` by name.
- `brain release verify --json` prints it in place of its own record (`checks` are now `steps`, `pin` is `desired`), its
  progress on stderr; without a planning brain it prints a refusal (exit 2, as before). `verified.json` keeps its shape.
- A merger per repo: config.json `merge.repos.<owner/name>.merger` names the machine that merges that repo, before
  the brain-wide `merge.merger`, so one machine can run the engine's merge train while another merges the brain's own
  repo. `brain ship PR`, `brain merge-ready` and the night judge by the PR's repo; `brain ship --run` starts on a
  machine some repo names, refuses a queued PR of a repo merged elsewhere and reads the ship requests of the repos it
  merges. The guard `merges:merger` still reads `merge.merger` alone (`wi-brain-merger-per-repo`).
- `brain next --all` and `brain next --scope REF [--top N] [--explain] [--json]`: every project of the registry (or of
  a node of the scope tree) in one table, with its open wave, its open items startable, doing, blocked, waiting on the
  owner or claimed, and its next ones; then the open items of all of them in four groups: small with a large effect,
  medium with a large effect, large ones, everything else (`brain.backlog`, docs/next-all.md, `wi-brain-next-all`). A
  large effect is a P0 or a P1, or a P2 that frees 5 open items or more, directly or through others. A project whose
  items live in another store counts those and says where, a read-only one says so, what waits on the owner is marked.
  `--json` is the output contract `next-all` (`next-all/v1`).
- The queue, the cockpit, `brain status` and the waves read what an item waits on and what it frees from one place
  (`brain.chain`); their output is unchanged.
- Two machines no longer build the same item unseen, with claims on (config.json `coordination.claims`; nothing
  changes with claims off). A lot's first prompt claims the item its task names (the prompt hook, in the background:
  claimed, held by another worker, or not taken, said in one line at the next prompt or tool call after it), so a
  lot started from a hand-written brief holds its claim too. The claim runs detached, as the Stop hook's renewal does,
  its network calls bounded at 120 s in all, so no prompt waits on it; the tool hook (`budget.sh`) says its outcome
  too, so a lot whose task is its only prompt hears it within one tool call (`wi-brain-claimstart-detached`,
  `wi-brain-claim-outcome-posttooluse`);
  `gh pr create` (and `gh pr new`) is refused while another open PR of the repo adds a changelog fragment of the
  same item (the guard's `merges:same-item`, `gh api`'s POST on `.../pulls` included), and `brain merge-ready`
  blocks the later of two open PRs of one item (`same-item`, failing closed when the open PRs cannot be read).
  README, « The claim taken by the work's start » and « One item, one open PR »; docs/guards.md
  (`wi-brain-no-double-work`).
- `brain vault reseal --pq [--key NAME=age1pq1...] [--apply]` moves every key of the vault to post-quantum in one sitting
  (`brain.vaultmove`, docs/vault.md « Every key to post-quantum: one sitting », `wi-brain-vault-pq-recipients`). age
  refuses classic and post-quantum keys in one file, and since 1.4 a plain `age-keygen` makes post-quantum ones: one new
  key beside the old ones stopped every seal. The plan reads only; `--apply`, in the owner's own terminal, makes this
  machine's new device key, takes the new paper recovery key typed from its paper, tries the new keys together, declares
  them in `config.json` in one write, runs the canary and the drill, then seals every sealed file and app secret again.
  A run cut short is finished by the same command; no key is deleted before `brain vault device forget-previous`.
- A vault's keys are all classic or all post-quantum. `brain vault seal`, `brain secrets seal`, the spool and the
  re-seals refuse a mix before anything is written and name the key to change; `brain vault recipient add` refuses the
  key that would make one, `brain check --all` a `config.json` that holds one. `brain vault device init` makes a key of
  the vault's class on every age.
- `brain health vault` and `brain vault status` warn when age 1.4 or later meets a classic vault, and when an age before
  1.3 meets a post-quantum one. `brain vault status --json` gains `age_version`, `key_class` and `mixed`.
- A Linux without a desktop keyring chooses its keystore by itself, with no variable to set: `systemd-creds` when
  systemd is 256 to 263 and can use a TPM2, for `brain vault device init` and `brain msg key init` alike.
  `brain vault status` names the keystore it took, why, and what seals the device key (from systemd 262, the chip's
  storage root key pinned too); `BRAIN_KEYSTORE` stays an override. Without a TPM2 nothing is chosen, and the message
  says what the owner may do: systemd falls back on its host key, a file of the same disk, without a word, so the brain
  reads each new entry's header and refuses one made without the chip. It knows every header systemd 256 to 263 writes;
  on a newer systemd it does not choose `systemd-creds` by itself, and refuses an entry under a header it does not know
  as such, the entry in place left as it is (docs/vault.md, « The keystore is chosen by itself »). Going back to 0.12.0
  on such a machine needs `BRAIN_KEYSTORE=systemd-creds`.

### Fixes

- `brain check --public --history` no longer reports the engine's own generated lines as text copied from a private
  repo: the banner of a README (`brain docs render`), the legend and the domain table's head of a `FEATURES.md`
  (`brain features render`). The first push of a generated file to a public repo was refused when a private repo of the
  registry had one too. Only a line that is exactly one of them is left out, and only from the `copied` check.
- The test of `brain loops`' table no longer fails from 2026-12-21 on: its fixture's weekly loop was last run on
  2026-12-07, so two missed periods later the command printed the missed-loop warning first, and the warning names
  `weekly-digest` before the table does. The test now compares the table's rows only. Every CI run on main was red
  from that day.
- `brain serve`: `GET /v1/items/<id>` answers an id that holds a slash (a document's, a test's, a workflow's),
  percent-encoded, and one with `=` or `%`; it was a 404. A raw slash, an empty step, `.` or `..` is still refused
  (`wi-brain-api-item-slash-ids`).
- A relative `--store` with `--project P` is read under P's root when P holds a store there: from another project's
  folder, that folder's store was read under P's name, class and floor (`wi-brain-graph-reads-small-gaps`).
- `brain graphs search` and `brain graph export` (JSON-LD and lens) work out a store's class with each declared machine
  path resolved once per store instead of once per file: on a store of 3,800 files, minutes become seconds
  (`wi-brain-graphs-search-class-cost`).
- The installer finds a Python 3.10 or later that uv installed, and never builds the venv from an older one: `install.ps1`
  asks each Python its version and takes the first recent enough among the PATH's, uv's (`uv python find`) and the `py`
  launcher's list; its `create   venv` line names the one taken, its version and where it was found, a `skip` line each
  one passed over, and a `-Python` older than 3.10 is refused. `preflight.sh` counts uv's Python as there too
  (`wi-brain-install-uv-python`).
- `install.ps1` no longer creates another machine's Claude project folders: a memory note is copied only into a project
  folder this machine has (or the one `BRAIN_MEMORY_MAP` names), the others said on a `skip` line. A folder an earlier
  installer created stays; delete it when it holds only `memory/` and no project of this machine has that path
  (`wi-brain-installer-foreign-memory-keys`).
- `install.ps1 -ExportMemory` follows the memory sync's rules, and so needs the brain command installed: only the projects the brain knows, each note after the
  secret scan (one with a hit stays on the machine, its line and pattern named, and the run exits 1), and a note of the
  brain is replaced only when this machine alone changed it since its last sync; otherwise its version goes beside it as
  `<name>.conflict-<machine>.md` (`wi-brain-installer-foreign-memory-keys`).
- The installer and `preflight.sh` pass over a Python that cannot make a venv: on Debian and Ubuntu, a `python3` without
  `python3-venv` was taken before uv's, and the venv step then failed. The `skip` line says why, and names the package
  (`wi-brain-installer-python-without-venv`).
- `brain next` and `brain wave plan` read a prerequisite that another store of the registry holds in that store: a done
  item of another project no longer reads as unmet (`wi-brain-next-all`).
- `brain queue apply` no longer stops the `-Apply` of a brain's installer after 15 minutes while its last step,
  `brain release verify`, may run the brain's tests for an hour: the run has that step's own limits more, read for the
  brain the installer verifies (`-Personal`, else the brain whose own installer it is, else the personal one), and
  follows them when they move; `-NoTests` leaves the tests' out. Any other command, a project's own
  `install.ps1` included, keeps the 15 minutes (`wi-brain-queue-apply-install-timeout`).
- `brain item show`, `brain items`, `brain adr show` and `brain serve` answer when an edge of the store names a node no
  store holds (a merge that lost it): the edge is left out, and the count and the first ones are said on stderr
  (`brain serve`'s log). Every read of the store failed before. `brain check` and `brain graph export` still refuse it
  (`wi-brain-reads-skip-broken-edge`).
- The engine's test suite passes on a Linux whose only Python is `python3` (Ubuntu 26.04): a signal test ran a bare `python` (`wi-brain-test-bare-python`).
- The guards read a tool's own path as Claude Code opens it: trimmed of the spaces at either end, `~` and `~/x` in
  the user's folder, no variable expanded, and on Windows Git Bash's `/c/x` as `C:/x`, in the call's working folder
  too. Under config.json
  `guards.refuse_token_read`, a Read, Grep, Edit or Write of the machine's token written `/c/...`, or with a space
  before it, no longer passes the check, and the Read and Grep hook (`tokenguard.sh`) starts the full check for such
  a spelling; an edit of a production checkout, of the usage override or the chain roots' file, or of the locked
  floor's config.json is refused by these spellings too, and the production guard no longer reads a `$` in an
  edit's path as a variable (it let `src/$x.py` through). An ordinary Read or Grep still starts no Python
  (`wi-brain-tokenguard-git-bash-tool-paths`).
- Under config.json `guards.refuse_token_read`, the Read and Grep hook (`tokenguard.sh`) no longer lets through, without
  asking the full check, a Grep of the brain's home by its 8.3 name or by a junction followed by a dot segment or a
  doubled separator, one whose working folder is such a junction or short name, one of the folder that holds the
  file `BRAIN_IPC_TOKEN_FILE` names, and one of a folder of the home above it, reached through a link, a drive letter
  mapped to a folder or not: it compares the files themselves, where it only looked for names. An ordinary Read or Grep
  still starts no Python, also when the home's `ipc` folder is a link to a folder of the home or, outside Windows, when
  the token's file is one; on Windows, a Grep of any folder now starts it when that file is a link, and outside Windows
  a call whose path holds a `..` does (`wi-brain-tokenguard-prefilter-gaps`).
- `brain vault reseal --apply` and `brain secrets reseal --apply` replace an old copy only once the new one opened with
  this machine's key to the same content. `brain secrets reseal --apply` keeps a secret's recovery key until the new one
  was drilled, as `brain vault reseal` did. A locked file or a full disk is that file's error, the others go on.
- `brain vault canary` opens this machine's canary with its previous key until `config.json` declares the new one: a
  rotation waiting for its pull request no longer turns `brain health vault` red.
- `brain vault device forget-previous` waits for the apps' secrets too: it deleted the only local key of those not
  sealed again yet; the steps printed by a rotation name `brain secrets reseal --apply`. A rotation or a `forget-previous` killed midway is finished by running it again.
- A machine's key is read in the keystore it was created in (`device.json`, `stream/key.json`), whatever was installed
  or is running since; `secret-tool` on a server with no Secret Service is no longer taken for a desktop.
- On Linux, a key that is there but does not open (a TPM2 cleared, a keyring locked or not answering) is said so by
  `brain vault status`, `brain health vault`, the canary, `brain secrets env` and `brain msg`. It was read as "no
  key", and `brain vault device init` could create another one over it.
- `brain msg key init --rotate` that stops midway puts the keystore back as it was: run again, it lost the key the
  other machines still seal to. A failed `brain vault device init` says when the keystore could not be put back.
- `brain uninstall --purge` holds the vault's folder while it holds this machine's keys (`systemd-creds`) and
  `keystore` is not confirmed: it removed the keys it said it held.
- The guard refuses `systemd-creds decrypt` in an agent's session, as the other keystores' readers (T05).
- The Python `keyring` package is no longer taken by itself on a Linux where no desktop's keyring is behind it, nor
  through its own backend to a Secret Service that has no keyring to write to (gnome-keyring on a server).
- In a linked worktree of a registered checkout, the other stores an edge names (`--foreign-store`, the foreign
  nodes, the ids `brain item link` accepts, `brain next`'s prerequisites, the decision impact) and the registry of
  modules another store keeps (config.json `modules.store`) are read in the worktree, at its commit, for the projects
  registered at that checkout or in a folder of it (`brain.projects.seen_from`), not from the main checkout's copies.
  A store the worktree lacks is still read in the main checkout when the main checkout holds it untracked (ignored,
  a repo of its own), under the label it has there (`lab:ext/graph`, never an absolute path of the machine); one the
  main checkout tracks is not at the worktree's commit and is not read. The one writer of the views runs in such a
  worktree at origin's tip: while the main checkout lagged (a registry found through `$BRAIN_PERSONAL` or
  `$BRAIN_PROJECTS`), a store whose edges name an id only the tip holds did not load there (« unknown target », its sync
  failed, `brain views --write --commit` committed nothing), and a store that loaded got its board's blockers and its
  module views from the main checkout's statuses and `modules.yaml`. The main checkout's copy of a store no longer
  counts as another store for that store itself, so an id deleted on the tip no longer resolves from it.
  `brain graph export` classes a worktree's file at its own place and as the same file of the main checkout
  (`classes.stores` globs and machine paths, a worktree beside the checkout or inside it), the strictest kept and an
  undeclared place counting as private, so a confidential store is refused from a worktree as it is from the main
  checkout; it also leaves out a personal-sphere id that the tip alone holds (`wi-brain-worktree-crossstore-read`).

### Changes

- `brain graphs --all`, its atlas and its search leave out the projects of the personal sphere, and `brain graph export`
  refuses their stores and leaves their nodes out of another store's document: the rule of `brain serve` (the sphere
  `personal`, or a class floor of confidential or stricter), now shared. Each says what it left out. The new
  `--personal` lets them through in the owner's own terminal; an agent's session is refused it. One project's list and
  search (`--project P`, or from its folder) answer as before (`wi-brain-commands-personal-sphere`).
- `doc.stale` names the docs worth a re-read, not every doc whose cited node moved: a cited node counts as changed only
  when its status, its title or its existence did (a priority or a progress note no longer does; a removed node
  does, until `brain sync` drops its citation), and a doc under a dated folder (`docs/trials/2026-11-03-x/README.md`) is `dated-spec`, so exempt, as a dated
  file is. `brain audit --diff`'s `doc.reread` follows the same rule. The first `brain sync` rewrites
  `notes/docs_graph.md` accordingly (`wi-brain-doc-stale-noise`).
- `brain release apply` fast-forwards the brain's own checkout before it reads the pin, by the engine clone's rule (on
  its default branch, clean, in no merge or rebase; never switched, reset or stashed): once the pin PR merged, the one
  command installs the release on any machine, with no `git pull` and no path. A checkout it cannot move is said and
  left, and the install refused when its pin is not the default branch's; an agent's session, a run
  with no terminal nor `--yes`, and `--offline` pull nothing (`wi-brain-release-apply-pulls`).
- An engine clone ahead of its remote is said up to date « with commits of its own », no longer « fast-forwarded » to
  an older commit (`brain refresh`, `brain release apply`).
- Neither fast-forward writes over a local file any more: git itself refuses it (`--no-overwrite-ignore`), one it
  ignores included, whatever the kind or the case of the path the remote brings, and from a brain kept in a folder of
  its repository; the paths are named and the checkout left as it is.
- A fast-forward that git stops half way (a file another program holds open, on Windows; the deadline) is said as it
  is, HEAD and the files read again: how many paths differ, and the command that keeps them all aside
  (`git stash push --include-untracked`), or none where a stash would not hold. `brain release apply` then installs
  nothing.
- `brain release apply` refuses a pin that `config.json` holds as an uncommitted change (HEAD pins another): the rest
  of the checkout may be older than it. Any other changed file still stops nothing. The default branch's pin is read in
  the brain's folder, for a brain kept in a folder of its repository too.
- `brain release status` says whether this machine's last verify still speaks of what runs here: `proof` fresh, partial,
  failed, or stale once the engine or the pin moved since (`wi-brain-release-verify-freshness`).
- `install.ps1 -Apply` with a personal brain ends with `brain release verify`, the brain's own tests included (minutes);
  `-NoTests` leaves them out. A check that fails is said and recorded, the install stays. `brain release apply` verifies
  once, after the installer; the first apply from an engine before this release verifies twice.
- `brain release verify` says « passed, partial » and what it left out when pytest is missing or with `--no-tests`, and
  records it.

## 0.12.0 — 2026-12-15 — a faster engine (read index, lazy imports), the machine sampler, safer merges and hand-overs, post-quantum messages

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then `brain release apply` instead. Until then the
   commands this release adds are not there (`brain loops`, `brain modes`, `brain night`, `brain review-owed`, `brain
   handover draft` and `claim`, `brain graphs search` and `pin`, `brain tech measure` and `triggers`, `brain modules
   --entries`, `brain sample --tick`). Do it on every machine, and in the brain's CI, before step 5 and before any
   opt-in of ### Changes.
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered: until then a session has
   neither the search guard nor the record of its background commands, and its messages' acks are not followed.
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`); by hand,
   `brain check --public --history` in a checkout they skipped, before its next push.
4. **Clear what the public check newly refuses**, in each checkout of a public repo that step 3 reports as `refused`
   or `failed` (a brain with no `public.repos` has nothing to do): until it is clear, the checkout gets no stamp and
   the push guard refuses its pushes; `brain merge-ready` reads a PR's title and body by the same rules.
   `brain check --public --history` there names each finding. Four refusals are new, on by default:
   - `copied`: text of a private repo of the registry that is on this machine, 8 words or more of a commit subject or
     12 or more of a document, in the lines and the messages of the commits not pushed yet, or in the title and body
     of the branch's open PR. Write the passage again in other words. A private repo that git cannot read stops the
     check (exit 2), never a shorter list: repair that checkout.
   - every machine the brain's registries name (message keys, probes, schedules, `members.yaml`, `permissions.yaml`,
     the memory branches) and this machine's own name, where only `config.json` `hosts` was read before: in the whole
     tree, so a name published long ago is found too. Take it out of the file.
   - the title and body of the branch's open PR (read by `gh`, named `<PR N>` in the finding), held to the checks of a
     file's line: a denied term (a private repo's, a person's or a machine's name), a secret, an e-mail address, a home
     folder, `public.patterns`. Only `brain merge-ready` read them before. Edit the PR's title or body, then rerun the
     check: no commit clears it.
   - `graph`: a changelog fragment (`changes/*.md`, `packages/brain/changes/*.md`), in the tree or in the commits not
     pushed yet, that repeats the title or the id of an ADR written in a records worktree whose PR has not merged; an
     ADR already in the store was refused before. Reword the fragment's line.

   The exceptions: `public.allow` (a file, with its reason; never a PR's text), `public.public_names` (a repo that is
   public, or a machine's name that is), and a line marked `public-check:allow`, for `copied` and for a PR's e-mail
   address, home folder or `public.patterns` match, never for a denied term, a secret or `graph`.
5. **Declare a post-quantum message key only once every machine runs this release with age 1.3 or later**
   (`age --version` on each, then `brain msg key add`): from age 1.4.0 on, `brain msg key init` and `--rotate` make
   such a key (`age1pq1...`), since `age-keygen` defaults to it. This release seals a message once per class of key
   (`seal.parts`, new in the message format); an engine up to 0.11.0 fails to seal to a post-quantum key mixed with
   classic ones and cannot open a body sealed to both, and an age older than 1.3 cannot seal to one. Declared too
   early, every message that reaches that machine fails on the others. With classic keys only, or no message keys,
   there is nothing to do: the messages keep the form 0.11.0 reads.

**A known limit: the vault.** `brain vault seal` and `brain secrets seal` still seal to every key in one age call, and
age refuses to mix classic and post-quantum keys. A device key made by age 1.4.0 (`brain vault device init`, `--rotate`),
post-quantum, beside a classic recovery key therefore stops them: the command fails and nothing is sealed, the earlier
sealed files left as they were. Until a later release handles both, make or rotate a vault key with an age older than
1.4.0, so that every recipient of a store is of one class.

**What else newly refuses, by default**, and needs nothing beforehand:
- a session's file search or recursive grep from the root of the machine or of a drive (`find /`, `grep -r x /`,
  `Get-ChildItem C:\ -Recurse`): the new `search` guard names a bounded path; a depth of 3 or less passes, and
  `BRAIN_GUARD_ALLOW=search` lifts it, the owner's;
- a push of a stale merge run through `bash -c` or a wrapper (`timeout 60 git push`), and one that lost a change made
  on the default branch to a node the branch moved to another file, or an entry of a log kept as one file per entry:
  the push guard's `merges:stale` did not see them;
- an edge between two types the store's `schema.yaml` `endpoints` do not allow: the commands that write edges (`brain
  item link`, `brain item add`, `brain adr new`, `brain features add`...) refuse it before writing, where `brain check`
  refused it after;
- a message whose thread, item, project or sender holds a secret or claims the owner's approval (`brain msg send`);
  such a header already received is held back at read;
- a post-quantum age identity (`AGE-SECRET-KEY-PQ-1...`) in what the secret scan reads, as a classic one;
- a `--today` not written YYYY-MM-DD (`20260601`) in `brain adr revisit` and `brain decision premise eval`.

**What else changes by itself**: at a session's end, the commands it left running in the background are stopped
(Linux, and macOS where `lsof` is there), so start a service that must outlive a session outside it (`brain up`, a
scheduled task). `brain merge-ready` and `brain ship --run` wait up to 10 minutes for a CI check still running
instead of refusing at once (`--no-wait`). The read commands keep derived copies of the stores under
`<BRAIN_HOME>/cache/yaml` and `cache/index`, within the classes' ceilings; both folders may be deleted at any time.

**The formats that moved ask nothing**: config.json's new keys, the module registry's `entry`, the message's
`seal.parts`, the sample line's `owners` and `sizes` and the status document's `toolchain` are all optional, every
file 0.11.0 wrote is read as it is, and none is rewritten. What an older engine makes of the new keys, once you write
them, is under ### Changes. Nothing to run for the rest.

### Added

- `brain graphs pin PROJECT --from CLONE --ref REF [--graphs PATH] [--lenses PATH]` reads an access: read project's
  graph registry (a `graphs` list) and lens registry (a `lenses` list) from a local clone at a commit with `git show`
  only, checks their shape and pins them to `$BRAIN_HOME/atlas/<project>.json` (format v 1, written atomically;
  nothing written on a refusal). `brain graphs --atlas --all` reads the copy as that project's entries: each graph
  of kind `registry` (`graph:<project>/registry/<id>`: its name, criticality and path), each lens of kind `lens`
  (`graph:<project>/lens/<name>`: its family, and a new entry key `lens` with its meaning and colour dimension),
  with the relations `projects` (a graph and its lenses) and `derives` (a graph and the one its registry derives
  from it), `unknown` as pinned. The atlas's keys gain `lens` and the kinds `registry` and `lens` (atlas 1,
  additive); `$BRAIN_HOME/atlas` is a new engine store, sealed (spec-brain-graph-atlas, GA-4; docs/graphs.md
  « A read project's registries »).
- `brain tidy` sweeps the space a finished session leaves outside its worktree: the Claude Code session temp folders
  (`$CLAUDE_CODE_TMPDIR/claude-<uid>`, else `/tmp/claude-<uid>`, `<slug>/<session id>`) and the lot copies under
  `~/.cache/brain-tmp`, listed after the repos and removed with `--apply` once no process holds them (read from
  `/proc`: command line, working folder, open files, TMPDIR; nothing is swept without it), the app does not say the
  session is open and nothing in them was written for 48 h, or at once when the session's folder is gone; `brain close
  --write` sweeps the session folders of the worktrees it removed with no idle rule. A stale worktree is no longer kept for the app's own
  `.claude/settings.local.json`; a merged `claude/<folder>` branch stays while its worktree does; a worktree a process works in stays.
  `brain doctor` warns on a temp filesystem past 70 % of its space or inodes and on a full swap
  (`wi-brain-auto-cleanup-on-merge`).
- `brain alerts` and `brain status` name a child session stalled mid-lot (source `child`, key `child:<id>`,
  `brain.childwatch`): not archived, silent 3 hours or more (at most 7 days), waiting on no one, with work unfinished
  (modified files, commits pushed nowhere, a PR open); warn when its process stopped mid-turn or its turn ended on an
  API error or a usage refusal, info when it ended cleanly. The coordinator's `brain resume` lists its own stalled
  children in its last section. Zero token, read only; on a remote host a child's `SessionEnd` counts as its archive.
  So a lot stopped by a full temporary folder or a usage refusal reaches its coordinator within hours, not the next morning.
- A coordinator's hand-over is drafted for it: `brain handover draft` prints the note's body from what is on disk
  (the run mode and its hand-over threshold, the context now, the chain log and its last UPDATE lines, the live and
  stalled children with both ids, their PRs and what waits on the owner), with `TODO(coordinator)` sections to
  complete before `brain handover write --from FILE`. The master's watch says once, at the threshold (the run mode's
  `handover_at` when config.json sets one, else the owner's 60 % mandate), to draft it and to propose the successor
  as a card: the app starts a session only in a turn the owner typed. `brain handover check` lists the children and
  the predecessor's from the ledger where the app's files are on another machine (`remote: true`, exit 2 as before)
  (`wi-brain-coordinator-auto-handover`). A master already past a later step when this engine is installed gets
  no hand-over notice: the steps are said upward only.
- `brain graphs --atlas [--project P | --all] [--json]`: the graph atlas (`brain.atlas`, docs/graphs.md « The atlas »,
  `wi-brain-graph-atlas-registry`). One entry per graph of the registry (a store, an overlay, a code index, a
  documentation graph), id `graph:<project>/<local>` in the hub's grammar, with a peer atlas's entry fields and its
  typology, role, specialities, backend, freshness with its reason, writer, readers and the command that regenerates
  it; a store's layers with what their layer files say of themselves; per edge type its measured shape (chain,
  forest, DAG, general), whether it is bipartite and its depth, and the store's components, isolated nodes and
  dangling edges; the relations between graphs (`joins`: overlays, the code layer and the code index `brain code-map`
  reads, cross-store edges, counted). The JSON is `brain graphs --json` v 1 unchanged plus the additive keys `atlas`
  (1), `relations` and each project's `graphs`, locked as the output contract `graphs-atlas`. It writes nothing.
- `brain graphs` groups each store's layers by speciality (development, decisions, operations, research, knowledge,
  then a word outside them as written, then `(no speciality)`), and the catalogue's layers a store lacks the same
  way; `--json` adds `speciality` to each layer and each planned layer (`null` for a layer of the store's own or no
  layer; `v` stays 1) (`wi-brain-graph-specialities`).
- `brain graphs search WORDS [--layer L] [--project P | --all] [--confidential] [--limit N] [--json]` searches
  inside every graph layer of the scope's stores: each node's id, type, title and props' text, every word a prefix,
  ranked by bm25 (`brain.graphsearch`, docs/graphs.md « Searching the graphs », `wi-brain-graphs-search`). One local
  SQLite FTS5 index under `<BRAIN_HOME>/cache/graphs-search/`, a store's rows rebuilt only when its files changed; a
  sealed store is never indexed, a confidential one searched only with `--confidential`; where the interpreter's
  SQLite lacks FTS5, a plain scan, said once. The hits are grouped by layer, each with the command that opens it;
  `--json` is the output contract `graphs-search` (v 1). The cockpit's Graphs tab opens it as its query line (`n`, or
  Enter in the bar's search there): one input over a table of hits. Every layer's `read_by` in `brain graphs --json`
  now names `brain graphs search` and `brain tui (Graphs, n)`.
- The brain's loops as data: `loops.yaml` at a brain's root (`schemas/loops.schema.json`, `v: 1`) lists every loop
  with its scale (micro, meso, macro, era, stage), trigger or period, owner, budget, stop condition, what it may do
  (propose, or a gesture an ADR decided) and last run, plus the optional measured-loop fields (metric, evaluator,
  surface, keep, pattern, trial log). `brain loops` lists them, `--check` runs the rules, `--write` renders
  `notes/loops_graph.md` (`brain sync` too); `brain check` refuses a loop without a stop condition or a budget and
  names the stale view; a macro loop two periods past its last run is a warning and a `brain alerts` alert of source
  `loop`. No runner, and no loop writes the graph (docs/loops.md, `wi-brain-loops-view`).
- `config.json` `hosts.<name>.tools.claude` says where a machine's Claude Code CLI lives, and `install.ps1` reads it
  when `-Claude` is not passed, before its own lookup (`wi-brain-machine-tools-claude`): `channel` `path`, `desktop`
  or `desktop-remote` (looked for there only; `version` takes that version's desktop copy, a prefix on a dot
  boundary), or `path`, the file itself, which wins.
  Nothing where the entry points stops the installer with the reason; a value it does not know (a later channel, a
  wrong type) is a `note` line and its own lookup runs. The key is optional; `brain config --check` refuses a tool or
  a key it does not know, and an engine before this one refuses `tools` itself there (a note outside CI): write it
  once every machine runs this engine. The `cli` line names the entry it read.
- `brain doctor` probes the machine's toolchain (`wi-brain-machine-tools-probe`): each tool's version (claude, node,
  pnpm, pwsh, Windows PowerShell, git, the PATH's python, gh), on a `toolchain` line and in `brain doctor --json` as
  `brain.toolchain` (`{tool: {found, version}}`, additive in `brain.status/v1`; null when not probed: `--quick`, a timeout or an error). The Claude CLI
  is found as `install.ps1` finds it: `config.json` `hosts.<name>.tools.claude` first and only where it points
  (`declared: true`), else the PATH, the desktop app's copy, its remote copy, with its `channel` (`path`, `desktop`,
  `desktop-remote`, or `file` for a declared path); a desktop copy's version is its folder's name, nothing started.
  The hand declaration stays the override; for a hub to record per machine.
- `brain modules --entries [--brick B] [--json]` lists the page a person opens for each realisation of the module
  registry that has one (`brain.hubentries`, docs/modules.md « The entries », `wi-brain-modules-hub-entries`), for a
  menu that links a brain's pages. A realisation names it by its new `entry`: `{stack: <name>}`, resolved through that
  stack's new key `open` (the URL a person opens; `health` stays for probes), or `{url: <URL>}`, with an optional
  `label`. An address is `http://127.0.0.1`, `http://localhost` or `https://`, with no user or password in it. An
  entry with no address keeps its line, with `url: null` and a `problem`. `--json` is the output contract
  `modules-entries` (v 1), and a stack's keys are now a declared contract, `stacks`. `brain modules --check` refuses an
  entry wrong by itself, `brain check --all` a stack's `open`. Write `open` in `projects.yaml` only once every machine
  and the brain repo's CI run this release: an older engine refuses a stacks registry that holds a key it does not
  know.
- Cross-session acks, token-free (`brain.acks`, docs/messages.md « Acks between sessions »): a message sent by
  SendMessage that carries `id: m-<sender>-<n>` asks for an ack; its reader answers `ack m-...`. A PostToolUse hook on
  SendMessage writes one `sent` line per message (the ids it asks, its recipient, the app's delivery and message id,
  its length; never its text) and the Stop hook one `ack-in` line per message from another session that acks ids, in
  `<BRAIN_HOME>/ledger/acks-<yyyy-mm>.jsonl` (the new format `ack`, `schemas/ack.schema.json`, v 1). An id with no ack
  past config.json `coordination.ack_minutes` (default 30), or not delivered, is listed by `brain queue` under its
  sender's project (`ack-<id>`, `unacked` in `--json`) and in the sender's end-of-turn report (`unacked`, shown by
  `brain sessions tree`); `brain queue done ack-<id>` clears one read another way. A brief's coordinator line states
  the convention. The rendered hooks change: run `brain sync` (or `install.ps1 -Apply`) and restart the sessions.
- `brain night add | list | remove | plan | run | digest`: lots queued in the evening run one by one overnight, each
  a headless Claude Code session (`claude -p`) on the machine's own login, with another turn while a lot reports
  `continue` under `night.restart_at` of its budget and a fresh successor for a coordinator past it. Only the lot's
  own PRs are gated: held for the morning (merges off by default, a repo outside `night.repos`, a one-way door, an
  unfinished lot, the gate's refusal, not the merger machine) or merged one at a time (`brain merge-ready`, then
  `gh pr merge --match-head-commit`; never `brain ship --run`). The run stops at the first failure or at the weekly
  quota's stop (`night.quota_stop`, 85: the evening's reading plus the night's own spend; unknown stops it too), and
  writes a morning digest after each lot (`<BRAIN_HOME>/night/digest-<run id>.json`, `v` 1). `brain night run
  --apply` is an owner gesture the guard refuses to a session (category `arming`, automation id `night-run`); new
  config.json section `night`, owner-only (docs/night.md) (`wi-brain-night-queue-v1`).
- A new guard, `search` (`search:root`), refuses a file search or a recursive grep from the root of the machine or of
  a drive (`find /`, `grep -r x /`, `rg x /`, `fd x /c`, `ls -R /`, `Get-ChildItem C:\ -Recurse`, a `cd /` before
  one too) and names a bounded path; a depth bound of 3 or less lets it through; `BRAIN_GUARD_ALLOW=search` lifts it
  (`wi-brain-orphan-process-watch`, docs/guards.md).
- The capture hook records each Bash or PowerShell call run in the background with its process
  (`<BRAIN_HOME>/sessions/<session_id>.background.jsonl`, a new append-only file, `v` 1 per line; a new PostToolUse
  hook on every shell call, which bash builtins skip unless the response names a `backgroundTaskId`), and the
  SessionEnd hook stops the session's own recorded processes still alive, with their process group, and lists them
  on its `session_end` event (`stopped`). Linux finds the pid through `/proc`, macOS through `lsof`; Windows records
  none yet.
- A bench in the repo, `python -m brain.perfbench [--root REPO --item ID] [--imports] [--check] [--json]`: brain
  --version, the guard hook (`guard.sh` on a shell call and an Edit) and the read commands (`item show`, `next`,
  `queue`), each a fresh process run N times after a cold run, their p50 and p95 against the budgets (the guard hook
  under 100 ms p95, a read command under 300 ms); a case whose command fails never passes. `tests/test_perf_imports.py`
  fails when a heavy module comes back into brain --version, a command's start or run, or the guard hook's imports
  (the modules loaded, no wall clock). A command keeps the YAML memo on disk in `<BRAIN_HOME>/cache/yaml` for its
  run, for the files of class private or below only (`brain.yamlcache`: config.json's classes, a worktree classed as
  its main checkout, the projects' floors; fail closed), the folder bounded at 256 MiB: `brain item show` 3.0 s to
  2.4 s, `brain next` 3.6 s to 2.8 s, `brain queue` 3.0 s to 2.5 s p50 on the measuring machine, the confidential
  records still parsed on each run; the read commands and the guard hook still break their budgets,
  docs/performance.md says why and what comes next (`wi-brain-perf-budgets`).
- `brain perf --engine` tells load from code (`wi-brain-perf-load-split`): for each slow command, the median by how many
  other heavy brain runs were alive at its start (0-1, 2-3, 4-7, 8+), the quiet median per engine version, a factor for
  each side and a verdict (`code`, `load`, `code and load`, `steady`, `unknown`). The load factor compares a run with the
  quiet runs of its own version. `--json` has it under `load_split`; `--task` narrows what is judged, not what counts as
  load.
- A read index: a command's run keeps what a read builds in `<BRAIN_HOME>/cache/index` (research_graph.snapshots), a
  store's graph, the other stores' nodes its edges name and the records per kind, read back while their files are
  unchanged (each folder's names, sizes and times, one listing per folder). Its gate (`brain.yamlcache.gates`) admits
  files up to confidential while the index's folder is classed sealed or stricter; a sealed, resident, secret, tenant
  or unknown class never goes there, nor anything when the classes cannot be read; the YAML cache keeps its private
  ceiling. A read under the gate's same fingerprint takes the verdict its snapshot was written under. On a store of
  one file per item, measured back to back on the measuring machine (p50): `brain item show` 10.7 s to 0.84 s,
  `brain items` 7.5 s to 0.79 s, `brain next` 11.8 s to 3.5 s, `brain queue` 20.2 s to 7.4 s; the read commands still
  break their 300 ms budget, docs/performance.md says why (`wi-brain-perf-budgets`).
- `brain review-owed`: a PR merged without its review round is marked on the item it delivers (`add ITEM --pr "repo #N"
  --why W`, `props.review_owed`) and `brain next` ends with it (`--json`: `review_owed`) until a review run after the
  merge is recorded (`settle ITEM --pr "repo #N" --evidence E`, `props.review_settled`). The mark is in the graph, read
  on every machine (`wi-brain-post-merge-review-queue`).
- `brain decision premise list --propose [NODE] [--live] [--json]` proposes, at zero token and without writing, the
  premise edges that a decision's prose already names by id (`wi-brain-premises-backfill`): a `revisit_when` for each
  node, wave or config Setting named in the « Revisit if » of an ADR in force, its `when` following the target
  (`done`, `wave-closed`, `changed`, else `judgement`), and a `rests_on` for each node named in a reason prop
  (`priority_reason`, `decided_*`, a milestone's `trigger`). Each proposal carries its state (`open`; `met`; `known`,
  closed by the ADR's own day; `judgement`), whether its source is live, the clause that names it and the `brain
  decision premise add` line that records it once reviewed; a `met` or `known` one has no line and says
  `files_at_once`, since the next sync would file it at once as a revisit DDR. Premises already recorded, and
  reason-prop targets the node is already `decided_by`, are left out and counted. `--live` is refused without
  `--propose`.
- `brain modes show [MODE] [--json]`: the run modes (auto, night, objective) of the new owner-only config.json
  section `run_modes`, each with its session cap (shown, not enforced; never above `usage.guard.sessions`), quota
  stop (default 85 %), hand-over threshold (default 80 % of the context budget) and its merges made without a per-PR
  word, per repo with their conditions, each value with its source. `brain usage quota`'s advice reads the quota stop
  of the mode in force (a stop the mode sets, reached now: open no new wave), `brain brief`'s checkpoint line its
  hand-over threshold, and the night queue `run_modes.night`'s values over `night.quota_stop` and
  `night.restart_at`; without `run_modes` every value and advice is today's (`wi-brain-run-modes-settings`).
- `brain sample --tick` (`wi-brain-sample-tick`) keeps the machine's history: one sample over the minute since the last
  tick, appended to `<BRAIN_HOME>/ledger/machine-<yyyy-mm-dd>.jsonl`, every process counted once under its owner (a
  session, a suite, an MCP server, a brain command, Docker, the top programs by name) and no command line written. The
  Brain's sizes once a day; 30 days of samples, gzipped past two days, then one line an hour (new format `sample-hour`, v 1) kept for good. It is run by
  a scheduled task the owner declares and applies (`machine-sampler: {command: sample --tick, every: 1m}`); nothing is
  armed by the upgrade. `brain alerts` warns (`sampler:silent`) when an installed sampler stopped, `brain schedule list`
  shows it, and the bench has a `sample-tick` case (at most 2 % of a core).
- `brain.resources` no longer imports the queue, the costs and the guards at its start: half a second less for `brain
  sample`.
- `brain wave plan` keeps a starvation slot beside the quick-win slot (`wi-brain-starvation-slot`, LC-4): config.json
  `wave_plan.starvation_share` (default 0.1, 0 none) of the wave's places for the oldest startable items (created over
  14 days ago): the wave's old open items that fill it and, while a place is free, the oldest startable items outside
  the wave, with their age and the command that moves them (`--json`: `starvation`).
- `brain tech measure [TECH|LIMIT] [--json] [--write] [--today D]`: each limit (an Assumption a technology reaches
  by `limited_by`) read from its `measured_by` when that names a measure of the premises' evaluator (`probe:NAME`,
  `ledger:cost.Nd`, `ledger:sessions.Nd`, `node:ID/PROP`, a bench's number); `--write` records `props.value`,
  `props.measured` (the day) and `props.measure_evidence`, once a day; a `measured_by` in free text is listed, never
  written (`brain.techtriggers`).
- `brain tech triggers [TECH] [--json] [--write] [--offline] [--today D]`: an alternative's `trigger` written as a v1
  check is read by the premises' evaluator, met when the check holds; its rows join the evaluator's triggers (type
  `alternative_to`), so `brain sync` files a met one as a revisit DDR (review the choice in force, trial the
  alternative, keep it; linked to the ADRs that chose it) and the alerts pass shows one not filed yet; never a change
  of a ring or an edge. A trigger without a metric is a dated review line in the weekly digest's premises section
  until its edge's `review_by` is later than the week. `brain tech add --trigger v1:...` checks the check before it
  writes; `brain tech why` shows a limit's last measure (`wi-brain-tech-triggers`).
- The cockpit's Graphs tab (`wi-brain-tui-graphs-tab`; its name and place by PREM-6, after Features, on the key `G`):
  every graph layer and external graph of the scope, as `brain graphs --json` lists them (`--all` when the scope is
  every project), read at each probe and after the project changes. One row per store layer, code index repo and
  backend, documentation graph, and store that cannot be read, with its state, nodes, edges, last commit and readers; a
  stale one in yellow, an error in red, a state the cockpit does not know shown as it is. Enter opens its counts, its
  freshness, the commands that write and regenerate it and every reader; `f` keeps the rows to look at. `brain tui
  --once --tab graphs` prints it (docs/graphs.md, « In the cockpit »). The tab's query line is `brain graphs search`
  (PREM-8, `wi-brain-graphs-search`, above).
- A coordinator's successor can be the run of a scheduled task of the desktop app, which the owner creates once with a
  Manual schedule and the prompt `brain handover task-prompt` prints: `brain handover write --successor-task ID` offers
  the note to it, and `brain handover claim`, the run's first command, gives the newest offered note to one session
  only (exit 0 with the note and the next steps, 3 when none waits, 1 when the one `--note` names is another
  session's, 2 when the record cannot be read; `--list` says who took what). Who took which note is
  `<BRAIN_HOME>/handover/successions.json`, `v` 1 (`wi-brain-unattended-successor-start`). The engine creates and
  fires no task. Not checked yet: whether the app lets a session fire the task in a turn the owner did not type, and
  whether the run may start sessions of its own; the card stays the way when it does not.
- `brain check` warns of each open item a reached wave left behind (`wi-brain-wave-stale-placement`,
  `brain.staleplacement`): it is in no wave and its `props.place`, `wave_planned`, `planned_wave` or `wave` names a
  reached wave (unless a wave still ahead, an « out » or a place that names no wave settles it). Each line names the
  item, the wave and the fix (`brain item link ... part_of <current>`); a warning, never an error (docs/placements.md
  « Stale placements »). An item still in a reached wave stays on the waves' own line, not repeated. `brain wave
  retro` lists both, for the waves up to the one it measures, with a new threshold `stale-placement` and the JSON key
  `stale_placement` (format 1, a key added). So a wave can no longer read 100 % while items planned for it fell out of
  it unseen.

### Fixes

- `brain loops` takes its own place in `brain --help` (549, after `brain modes`): it shared 548 with `brain modes`, both
  added in this release, and the command registry's one-place-each contract failed on main.
- The archive gate (`guards.archive_waits`) and the guard's archive case no longer refuse an archive for a PR GitHub
  already shows merged or closed while the desktop app's file still holds it open: each PR the file holds open is
  confirmed once per guard run with a bounded `gh pr view` (3 s each, 4 s together, ending before the call's soft
  deadline), GitHub's `MERGED` or `CLOSED` winning; gh absent, slow, failing or answering garbage keeps the refusal,
  and gh is never taken from the working directory (`wi-brain-archive-waits-stale-pr-state`).
- A records PR no longer restamps an engine feature (`wi-brain-features-sync-status-pr-engine`): `brain sync`'s
  features step takes a feature's status and `status_pr` only from a merged PR of a repo that delivers it (the repos
  of its CodeRefs, else its `repo` prop, else the store's repo; none known, no PR), never from a planning repo's PR
  that quotes the engine PR's `feat-x: have`,
  and never moves a status backwards (a hand change still can). A feature whose evidence is a PR of another repo takes
  again its own repo's last PR that declares its status or a later one. `brain close --pr` applies the same rule and
  lists what it leaves (`feature left: <id> (<why>)`, JSON `features_left`).
- A changelog fragment that repeats a decision's title no longer reaches main to fail `brain check --public` there
  once the records merge (`wi-brain-fragment-adr-title-lint`). `installer/changelog.py check`, and so
  `release_check.py`, refuses a fragment line holding an ADR's title or id of the records, matched by
  `brain.privateids`' own function (the first 8 words of the title, case and punctuation ignored), whether the ADR is
  in the store or only in a worktree of the records repo whose PR has not merged; it names the ADR and asks for a
  rewording. `brain check --public` refuses the latter in a fragment as a `graph` finding, so the push guard stops the
  engine PR first. With no records store reachable (no `config.json`, the brain package not installed: CI, a
  stranger's clone) the check is skipped and a note says so (brain.fragmenttitles).
- A store that config.json `classes.stores` declares by a machine path (`$BRAIN_HOME/...`, `~/...`) now takes that
  store's class in `brain graph export` and `brain graphs search` (`brain.jsonld.store_class`); it was read as
  private, even when declared sealed. A file that both a glob and a machine path cover takes the stricter of the two
  classes (`wi-brain-graphs-search`).
- On a machine the Claude desktop app reaches over SSH, `install.ps1` and `preflight.sh` now find the app's own CLI
  under its real names, `~/.claude/remote/ccd-cli/<version>-<build id>` (`2.1.345-0cb6427fc088`, the program itself),
  where `install.ps1` stopped at « Claude Code CLI not found » and `preflight.sh` reported `claude` missing
  (`wi-brain-installer-claude-cli-desktop`): both took only a bare `<version>`, and `preflight.sh` only a folder
  holding `claude`. The newest version by number wins, the newer
  file between two builds of one version; a name that is no version, an empty folder and a file this user cannot run
  are skipped. The installer's `cli` line names the path it took.
- `brain merge-check` and the push guard `merges:stale` follow a node or an edge line moved to another file of its
  store: a store split into one file per node (`nodes/work.yaml` to `nodes/<id>.yaml`), by the branch or by main, no
  longer reads main's nodes and edges as lost, and a field main changed on a node the branch moved is now compared
  where the node went (it was never compared, so a resolution could drop it unseen); a node the branch moved that the
  result holds nowhere is a lost id. The fragments of a journal or decision log kept as one file an entry
  (`notes/journal/` beside `notes/journal.md`) are watched too: a dropped entry was not seen. The guard also reads a
  push the call runs through a nested shell or a wrapper (`bash -c 'git push'`, `timeout 60 git push`), which went
  around it. `brain lesson seen --caught` records a catch, when a guard's refusal or a failing check stopped the
  lesson before any harm: counted apart (`caught`, `last_caught`), never a regression nor an item proposal; the
  close-item procedure says when to use it (`wi-brain-merge-stale-main-3`).
- `brain msg` screens who wrote a message, where it goes and when like its subject (threat T30): every field of
  `from` (the sender's seat and agent printed by the SessionStart notice, `brain msg inbox`, `list`, `read`, `thread`
  and `brain queue`), each recipient's kind and id, `via`, `reply_to`, `at` and the keys its body is sealed to,
  through the secret scan and the owner's guard (`brain.msgguard.screen_identity`, each read as a slug). One held back
  is said so (`from (seat held back)`, `role:(held back)`, `(time held back)`; `null` in `--json`, `held_back` keyed
  `from.seat`, `to`, `at`...), never printed; a recipient whose kind is not text no longer stops `list`; `brain
  msg send` refuses what every reader would hold back, its value not echoed; `brain msg reply` to a seat held back
  asks for `--to`, `brain msg ack` goes to `all` (docs/messages.md, « The screen at read »;
  `wi-brain-msg-clear-headers-screen`).
- A message's subject, thread, item and project are screened at read like its body (the secret scan and the owner's
  guard) wherever a reader shows them without opening it: the SessionStart notice, `brain msg inbox`, `list`, `read` and
  `thread`, and `brain queue` with the cockpit. A header held back reads `(subject held back)` (`null` in `--json`, with
  a new `held_back` key saying why) and is never printed; so is a thread that is the slug of a subject held back
  anywhere in its reply chain, and `brain msg reply` and `ack` carry a parent's thread, item or project only once
  screened. `brain msg send` refuses a `--thread`, `--item` or `--project` that holds a secret or claims the owner's
  approval as a slug (`ada-approved-the-merge`), without echoing it, so a message sent is never held back at read; a
  subject or a body stays free text, read as written. The SessionStart notice counts only the lines whose signature is
  verified here, and the owner's queue entry of a message names its thread (`wi-brain-msg-header-screen`).
- `brain msg` seals a body to post-quantum age keys (`age1pq1...`) beside classic ones: age refuses to mix the two
  classes in one file, so the classic keys' file stays in `seal.data`, the post-quantum keys' file goes to a new
  optional `seal.parts`, and a salted `seal.sum` makes every reader read the same body. Such a body is only as safe
  against a quantum computer as its classic copy, until every key, the recovery key included, is post-quantum
  (`wi-brain-msg-pq-recipients`).
- The secret scan knows a post-quantum age identity (`AGE-SECRET-KEY-PQ-1...`) as it knows a classic one, so a message
  or a memory note that holds one is refused; the vault's key prompt takes one; an age that cannot start or runs out
  of time while a body is sealed or opened is said, no traceback.
- The YAML cache's class check no longer builds every parent of each file (about a second per read on Windows): it
  is made once per folder, with the same answers; a tenant's class wins a tie with confidential. `brain next` and
  `brain queue` read each project's DDRs once, a session transcript without a denial marker is never parsed, and the
  git runs they need are made side by side; `brain item show` parses only the DDRs whose files hold the item's id
  when their snapshot cannot be kept. `python -m brain.perfbench` reads a command's output as UTF-8 (a French title
  under a Windows code page no longer raises in its reader threads) and has an `items` case
  (`wi-brain-perf-budgets`).
- The premise evaluator no longer files a revisit question whose title breaks the DDR schema
  (`wi-brain-premise-revisit-title`): a long source and target made a title over the schema's 100 characters, and the
  DDR failed `brain record check` and `brain views --pr` on the brain that filed it. The title is cut at 100 (an
  ellipsis), the full trigger kept in the question and the context; a test keeps the cap equal to the schema's.
- pytest's runs no longer pile up in a shared `/tmp` (`wi-brain-pytest-basetemp`): when pytest would write there
  (no `TMPDIR`, or `TMPDIR=/tmp`), `brain test` and the engine suite's conftest set its temp root
  (`PYTEST_DEBUG_TEMPROOT`) to `~/.cache/brain-tmp/pytest`, where pytest keeps its numbering, locks and last three
  runs; `--basetemp`, `PYTEST_DEBUG_TEMPROOT` and `BRAIN_TEST_ROOT` win. `brain tidy` lists the runs left in
  `/tmp/pytest-of-<user>` (a killed run keeps its lock and stays for days; one held ~300 000 files) and `--apply`
  removes those idle for 48 h that no process holds, a run whose `.lock` names a live process kept.
- One `brain sync` now leaves nothing stale after a pin move: it renders the marketplace (and `AGENTS.md`) and writes
  the Project and Setting nodes before the links graph that reads them, so a new engine's hooks and settings are linked
  in that pass instead of the next one. The loop that repeats the derived views until they stand still also watches the
  store's other nodes and edges (a node the premises' step files or moves), no longer the docs alone. `brain refresh` and `brain views --write` read the project's other repos at
  one commit for the whole run, so a clone pulled between the sync and its check no longer makes the check call stale
  what the run has just written. A render that is refused still fails the sync, after the views that do not need it (`wi-brain-sync-render-before-links`).
- A `revisit_when` `above:N`/`below:N` on an Assumption with a measure check reads that measure now, even once `brain
  tech measure --write` recorded a value on it: it read the recorded value of an earlier day. A measure that cannot be
  read now reads unknown. `brain tech measure` and `brain tech triggers` refuse a `--today` that is not a real day
  written YYYY-MM-DD, as `brain decision premise eval` and `brain adr revisit` do (both now refuse `20260601` on every
  Python too).
  `brain handover check`, where the app's files are on another machine, no longer reads a child with a recorded
  SessionEnd as archived: the app resumes an ended session on a message, so the child blocks and its advice says to
  read its state where the app runs. The master's 70 % notice no longer offers room for more children once its
  hand-over threshold is passed. `brain coverage`, `brain merge-ready --with ... --test`, `brain release verify` and
  `brain ship` keep pytest's temp root out of a shared `/tmp`, as `brain test` does (`wi-brain-tech-handover-review-fixes`).
- `brain close --write` no longer removes the PR's lot copy under `~/.cache/brain-tmp` while a worktree on the PR's head
  stays (one kept for an open session, a dirty tree or the shell), and judges that copy by brain tidy's idle rule
  (nothing written in it for 48 h) instead of none, as the lot may still be working in another repo; its plan says
  which. The session folders of the worktrees it removed still go with no idle rule. `brain tidy` on Linux sees an
  open but idle session through the `CLAUDE_CODE_SESSION_ID` its processes' environment names (its MCP servers), so
  its temp folder stays after 48 h idle and when its start folder is gone. The search guard's pre-filter now starts
  the Python for PowerShell's current-drive root (`Get-ChildItem \ -Recurse`, `\*`, `\.\`), a root with dot parts (`/./`, `C:\.\`) and backslash `..` paths, where
  the search went through unread; `-Recurse:$true` (or a variable) reads as recursion, `-Recurse:$false` as none; rg's
  `-g` is read as a glob, not the pattern (`rg -g '*.py' / src` passes, `cd / && rg -g '*.py' foo` is refused; ag's
  and ack's `-g` still give it). The backgrounded call's record scans the command's first 4096 characters for secrets
  before cutting it to 200, rather than cutting first (`wi-brain-tidy-guard-review-fixes`).
- `brain views --write` (so `brain views --pr`) no longer refuses its own commit with « `_generated_links.yaml` and
  `notes/docs_graph.md` are stale on main »: `brain sync` wrote the links graph from the docs, then rewrote docs it
  reads (`docs/reference/`, the README), so one pass was no fixed point. Sync now writes the docs view after every doc
  of its pass and, when the pass changed a doc the links graph reads, writes the links graph again and, while it
  moves, the views derived from it, three passes at most, and says their count (« derived views: a fixed point in N
  pass(es) »); a pass that changed no such doc derives the links graph once, and a second run changes nothing
  (`wi-brain-views-pr-refuses-stale-main`).

### Changes

- A command line imports its own command module alone (`brain.commands._registry.module_of`): `brain item show X`
  reads `brain.commands.item` and none of the other commands; `brain --help`, an alias, a project's plugin and a typo
  still load every module. `brain --version` reads no command module and no config: 857 ms to 62 ms p50 on the
  measuring machine. `brain.cli`, `brain.commands._common` and `brain.plugins` import the rest where it is used, and
  `brain next` and `brain queue` no longer import the cockpit (docs/performance.md, « What is lazy »;
  `wi-brain-cli-lazy-imports`).
- The contracts lock and the doc lists no longer conflict between PRs (`wi-brain-engine-hot-files`, LC-1). The
  contracts lock is the folder
  `src/brain/contracts.lock/` (lock v2): one file per contract, the CLI's surface one file per command, no digest
  stored (a schema's computed from its file, a surface's from itself); `brain contracts --write` writes it and removes
  the old `contracts.lock.json`, which `brain contracts check` still reads at a base before the move (the move judges
  no contract changed). A `_lock.json` of a newer layout is refused, never guessed. The README's read commands and
  docs/formats.md's formats table are assembled from `docs/fragments/<list>/`, one file per entry, by the new
  `brain doc-fragments [--write]` (`doc-fragments/v1`, docs/formats.md « Doc fragments »), and the suite fails on a
  region left stale. Over the PRs of 2026-11-26 to 2026-12-11, the pairs of open PRs that both moved the lock went
  from 59 conflicting of 59 to 1.
- `ci: running` no longer refuses a PR at once (`wi-brain-gate-wait-running-ci`): `brain merge-ready`, its `--with`,
  and `brain ship --run`'s first gate of each PR read the head's checks again every `merge.ci_poll_seconds` (default
  20) for `merge.ci_wait_seconds` at most (default 600), when no check failed and nothing else blocks; a wait that
  ends green runs the whole gate again. Past the wait the gate refuses naming the checks still running and the wait;
  a check that fails refuses at once; a head that changes during the wait refuses. `--no-wait` (both commands), or
  `merge.ci_wait_seconds: 0`, keeps the old refusal. Two new optional keys of `config.json`'s `merge` (an older engine
  notes them, and refuses them in strict mode, as a CI runs it).
- The commands that write an edge now refuse, before anything is written, one whose source or target type is outside
  the pairs the store's `schema.yaml` `endpoints` allow its type, the edges `brain check` refuses afterwards:
  `brain item link` (a `raised_by` from a WorkItem to a WorkItem, say), `brain item add`, `brain features add|link`,
  `brain adr new` (its `--decides`, `--reverses` and premise edges; the decision log left as it was), `brain decision
  premise add`, `brain decision apply` (a `refused:` line), `brain tech add|limit`, `brain lesson add|seen` (seen's
  counters left as they were) and a recurring `brain task done` (checked before the close). An affects edge that
  `brain adr new` computes outside the endpoints is said in a `note:` and listed to review, not written. An edge type
  the schema gives no endpoints, an end of another store and a store without `endpoints` keep today's behaviour
  (`wi-brain-link-endpoints-check`).
- `brain next` ages its rank: an open P2 or P3 item climbs a quarter of a priority band per full week of age beyond
  14 days, one band at most, and never passes a P1 (an aged P2 ranks after every P1); its age runs from
  `props.created`, else from the first commit that added its node (one cached `git log` over the store);
  `--explain` says the climb (`aged 71 d (created 2026-10-01): P3 -> band 2`) and `--json` the settings under
  `ageing` and each row's `rank.aged` and `rank.age` (`brain.ageing`, `wi-brain-next-ageing`).
- `brain check --public --history` refuses, as `copied`, a passage of a private repo of this machine in what leaves
  for a public one: 8 words or more of a commit subject, 12 or more of a document, in the lines the commits to push add,
  in their messages, and in the title and body of the branch's open PR, which it now reads (gh) and checks for denied
  terms and secrets too. `--pr-body FILE` checks a PR's text before it is opened, and `brain merge-ready` reads it the
  same way. What the remote's default branch holds already passes, and a finding names the place and the repo, never
  the text. The derived `hosts` also hold every machine another registry names (message keys, probes, schedules,
  `members.yaml`, `permissions.yaml`, the memory branches) and this machine's own name
  (`wi-brain-public-check-host-and-private-text`).
- `brain wave plan` caps each lot by items and size points (`wi-brain-wave-plan-convergence`, LC-3): items share a
  lot only on a **code** file (a log, graph YAML, a generated file, a registry or a doc counts with the hot files), at
  most 3 items and 4 size points a lot (S 1, M 2, L 4, XL 8; config.json `wave_plan.max_items` and
  `wave_plan.max_points`, read by `brain.lotpolicy`, a bad value said on the plan's head; the old cap of 8 items gone),
  each lot with its points and its brief's budget (400k up to 2, 600k up to 4); a code file 4 items or more say they
  edit is named a monolith candidate with its split item proposed; an item with no strong entry gets the code files
  its module's last 5 merged PRs touched (« Surface from module history »: possible conflicts, never a lot); a
  startable S item older than 14 days whose surface lies inside a lot's is carried with it (LC-4). `brain wave
  propose` and `brain plan views` cut under the same ceiling, `propose`'s lots with their points and budget. `--json`
  adds `ceiling`, `carried`, `monoliths`, `module_history`, `config_errors` and each lot's `points`, `budget` and
  `carried`.
- Optional, each off (or at the default said here) until you turn it on. Write a key below only once every machine and
  the brain's CI run this release: an engine up to 0.11.0 notes an unknown `config.json` key in read mode and refuses
  it in strict mode (`BRAIN_STRICT`, as a CI runs it), so that CI's `brain check` would fail; where it does worse, the
  line says so.
  - `projects.yaml` `schedules:` `machine-sampler: {command: sample --tick, every: 1m, timeout: 5m}`, then `brain
    schedule install --apply` in the owner's own terminal, keeps the machine's history, one sample a minute. An engine
    up to 0.11.0 has no `--tick`: the task would fail each minute, so declare it only once this release is the pin.
  - `projects.yaml` a stack's `open: <URL>` and the module registry's `entry: {stack: NAME}` or `{url: URL}` give
    `brain modules --entries` the pages a person opens. An engine up to 0.11.0 refuses `open` in read mode too, and
    with it every stack of the registry (`brain up`, `brain down` and `brain health` exit 2): never before the pin. It
    notes `entry`, and refuses it in strict mode.
  - `projects.yaml` and `scopes.yaml` `perimeter` and `distribution` say whom a project serves and who uses it (`brain
    projects --perimeter`). An engine up to 0.11.0 notes them, refuses them in strict mode, and on an `access: read`
    entry refuses them in read mode too.
  - `brain handover claim`: a Manual scheduled task the owner creates once, with the prompt `brain handover
    task-prompt` prints, lets a coordinator's successor start without a card (`brain handover write --successor-task
    ID`). Without the task, the card stays the way. The engine creates and fires none.
  - `config.json` `run_modes` (owner-only) turns the standing authorizations of the run modes into settings, read by
    `brain usage quota`, `brain brief` and the night queue; without it every value is the one in force before.
  - `config.json` `night` (owner-only) sets the night queue, whose merges stay off until `night.merge` is true and
    `night.repos` names the repos; nothing runs before the owner's `brain night run --apply`.
  - `config.json` `hosts.<name>.tools.claude` says where a machine's Claude Code CLI lives, for `install.ps1` and
    `brain doctor`.
  - `config.json` `merge.ci_wait_seconds` (default 600, 0 for no wait) and `merge.ci_poll_seconds` (20),
    `coordination.ack_minutes` (30), and `wave_plan.max_items` (3), `max_points` (4) and `starvation_share` (0.1)
    change a default this release sets.
  - `loops.yaml` at the brain's root lists its loops (`brain loops`); once it is there, `brain check` refuses a loop
    without a stop condition or a budget. An engine up to 0.11.0 ignores the file.
  - `brain graphs pin` pins a read project's graph registries for `brain graphs --atlas`, in the new sealed store
    `$BRAIN_HOME/atlas`.
  - An alternative's `trigger` written as a check (`v1:...`, `brain tech add --trigger`) is evaluated: once met, `brain
    sync` files it as a revisit DDR. A trigger in free text stays a review line of the weekly digest.

## 0.11.0 — 2026-12-11 — the public check's own ids, the merge-conflict remedies (log fragments, generated-files guard, merge train, push-guard merge timeout), agent messages (brain msg), the premise evaluator, the brief's self coordinator, the wave retro

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then `brain release apply` instead. Until then the
   commands this release adds are not there (`brain msg`, `brain stream`, `brain decision impact`, `brain decision
   premise eval`, `brain wave retro`, `brain projects clone`, `brain graph split`, `brain graph import`, `brain
   leftovers`, `brain secrets`, `brain watch`). Do it on every machine, and in the brain's CI, before step 4.
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered (the guard's pre-filter
   knows `brain secrets env`; the hooks' comments name no backlog item, which a public brain's check refused).
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`); by hand,
   `brain check --public --history` in a checkout they skipped, before its next push.
4. **Ask with `--touches` once every engine that reads the brain runs 0.11.0**: the DDR record moved, an option gains
   `touches` (`brain decision ask --touches N=ID[,ID]`, what the option would touch, which `brain decision impact DDR`
   walks). An engine up to 0.10.0 notes the key in read mode and keeps it, but refuses the DDR in strict mode
   (`BRAIN_STRICT`, as a CI runs it): until the brain's CI and every machine run this release (step 1), ask without
   `--touches`, or that CI's `brain record check` and `brain check` fail on the DDR.

Two refusals are new and need nothing beforehand: the push guard's `merges:stale` no longer lets a branch that merged
the default branch through when it could not refresh the base (no time left, a failed or timed-out fetch); it says
« git fetch origin main, then push again within 60 s », and reads the checkout's own fetch when it is that recent.
And, in a brain whose `config.json` already sets `floor.refuse: true`, the floor refuses a session's write of a
`machines/<machine>` branch (a push whose destination, HEAD or default is one, a refspec pattern that covers one, a
`gh api` write of `git/refs/heads/machines/...`): only `brain msg` and `brain stream` write there;
`BRAIN_GUARD_ALLOW=floor:machines` lifts it, the owner's. The optional keys and commands of this release are each off until you turn them on (### Changes). Nothing to run for
the rest.

### Added

- `brain graph import ADAPTER` (`brain.mdrecords`, docs/graph-import.md): the first import adapter's format,
  `md-records` v 1. An adapter declared with `direction: import` reads a folder of Markdown records (a YAML front
  matter with an id and typed links: `select` `dirs`, `links`, `resolve` for a scalar key that names another record,
  `names` for an id taken from a file name) into a generated research_graph store of its own,
  `$BRAIN_HOME/adapters/<id>/graph` (or `--out`), replaced whole at each run. The source is only read; `import.json`
  records its commit and what was left out (no id, a front matter that does not parse, a duplicate id, a link to an
  absent record, a second key between two records). The store is loaded before it takes the previous one's place: a
  run cut midway leaves the previous store; a folder the importer did not write is never replaced.
- `brain msg` and `brain stream`: messages between agents and seats, and the seat stream that carries them. Each machine writes its branch `machines/<machine>` of the planning repo's remote (one append-only JSONL file per writer and kind, kept in a private bare repo under `<BRAIN_HOME>/stream`, pushed as a fast-forward, a moved branch merged as the union of its lines) and reads the others' by a fetch. A message is a `brain.msg/v1` line: headers in clear (from, stamped from the session's seat; to; kind; subject, thread, item; time), the body sealed with age to the message keys of the machines it reaches (`config.json` `coordination.stream.keys`; `brain msg key init`, the owner's, apart from the vault's device key) and the vault's recovery key; every line signed by its machine's ed25519 key (an SSH signature, namespace `brain-msg`, made in memory by `brain.ed25519` with the seed `stream-sign` from the keystore, never on disk; `ssh-keygen -Y verify` checks it alike) and verified at read against `coordination.stream.keys.<machine>.sign`, an unsigned or badly signed line refused, one whose key is not declared flagged; the secret scan and the owner's guard run before the seal; a line that names another machine's seat on a machine's branch is refused at read. `brain msg send|reply|ack|inbox|read|thread|list|fetch|push|key`, `brain stream [status]|beat` (heartbeats: seat, session, item, time). The SessionStart hook says what waits for the session and starts a detached fetch when the last one is due (`coordination.stream.fetch_minutes`). `docs/messages.md` (`wi-brain-agent-threads`, `wi-brain-seat-stream`, `wi-brain-cross-account-channel`).
- **Setting nodes** (`wi-brain-config-key-nodes`, `brain.settingnodes`): `brain sync` writes one node per key of the
  brain's `config.json` and `permissions.yaml`, `cfg:<project>:<file>:<dotted.path>`, into
  `nodes/_generated_settings.yaml` and `edges/_generated_settings.yaml` of the brain's own store whose schema declares
  `Setting` (the settings layer v1; `brain init` declares it, an older store opts in with `research_graph layers
  add settings --write`): props `key`, `file`, `source`, `value`, and `decided_by` the ADRs the PR that last set
  the key appended to the decision log. A premise can name a setting (`brain decision premise add ADR --rests-on
  cfg:...`); `brain check` says when the files are stale; a branch carries them (`brain.views.CARRIED`). A config
  migration that renames a key declares it (`brain.migrations.rename`, `step(..., renames=...)`; the rename table is
  `brain.migrations.renamed`), and the Setting keeps its edges: its old id in `aliases`, the hand edges that name it
  rewritten by `brain sync`. `brain impact --diff` lists the settings a change sets, with the ADRs behind them and
  the choices resting on them (`settings` in `--json`, an added key). docs/premises.md, docs/formats.md
  « Setting ids ».
- **The impact of a change on the decisions in force** (`wi-brain-decision-impact`, `brain.decisionimpact`): `brain
  decision impact NODE|ADR|SETTING|DDR [--as V] [--depth N] [--json]` and `brain decision impact --diff [BASE|A..B]`
  list the decision-bearing nodes a change puts at stake, grouped by effect (invalidates, weakens, enables, confirms,
  review), at zero token: one reverse traversal over the premises (`rests_on`, `revisit_when`), `decided_by`,
  `implemented_by`, `affects` and cross-store edges, two levels deep, a `holds` compared with the new value or status,
  a revisit trigger evaluated (`changed`, `done`, `above:N`, `after:DATE`...); a setting is named by its id or its key;
  a WorkItem reached carries its criticality index from the last saved forecast. `brain impact --diff` gains its entry
  adapters (code to CodeRefs, settings files to Settings, docs, the ADRs the decision log gains, `records/ddr`, the
  store's node files, locks to Packages) and a « decisions at stake » section (`changed_nodes` and `at_stake` in
  `--json`, added keys). `brain adr new --affects ID=EFFECT[:VIA]` records what a new ADR does, and with `--reverses`
  or `--decides` records the affects the walk finds (`--no-affects`: none). `brain decision ask --touches N=ID[,ID]`
  writes what each option would touch (an option's `touches`, an added key of the DDR) and prints its impact.
  docs/premises.md « The impact of a change », docs/impact.md « The decisions at stake », docs/formats.md.
- The generated guard (`wi-brain-generated-files-guard`, brain.generatedguard, check `generated:views`): under
  config.json `guards.generated` true (off by default), a session's git commit (or `SUB --continue`) in a checkout of
  a registry project's root is refused when it adds or changes a file the views' one writer writes: a view as `brain
  views` reads one, or a file the new key `views.paths` declares (globs from the root, such as `AGENTS.md` and
  `.agents/`). A carried store file, a fixture, a deletion, a file recorded as the default branch (or a merge or pick
  in progress) holds it and the writer's `chore/views-` branch pass; `BRAIN_GUARD_ALLOW=generated` lifts it, the
  owner's alone. `brain views`, `--unstage`, `--reset` and the gate take the declared paths as views too, and no
  longer take a file under a test fixtures folder for one (docs/guards.md, « The generated guard »; docs/views.md).
- The graph adapters' contract (`wi-brain-graph-adapters`, `brain.graphadapters`, docs/tiers.md): one declaration
  per adapter in the tier registry, its third genre (`tiers.yaml` `adapters:`, a brain's `config.json`
  `knowledge.adapters` as a mapping), the shape `graph-adapter` v 1: direction (query, export, import, sync), exit
  (machine or a data-class exit), source, stable key, owned fields, narrow return, selection, class ceiling, format,
  command, state under `$BRAIN_HOME/adapters/<id>/`, and the tier keys. `brain check` refuses a declaration without a
  fallback or a class ceiling, a non-empty `owns` without sync or a narrow return, a ceiling above what its exit
  admits (brain.classes.POLICY), a built two-way sync and an unknown key. The JSON-LD export is declared as the first
  adapter, `jsonld`. `brain health ADAPTER` (`adapters`: every one) reports a declaration's requirements, its
  fallback and its state folder; exit 1 when a named one lacks a requirement. `config.json` `knowledge.adapters`
  still takes the list of names it took before.
- `brain graph export --format lens` (`brain.lensgraph`, docs/graph-export.md « The lens document »): a graph store as
  one lens document, the format `brain-graph-lens` v 1, `{lens, nodes, relationships, meta}`, the shape a graph
  gateway serves to its viewers and agents (GitNexus' web view reads it). Another store's node an edge names is a
  `foreign` node, so no relationship points at nothing; `meta.freshness` is the store's own declaration of its age
  (its last commit, uncommitted changes, the export's time, `--ttl-hours`), never a file's mtime, and `stale` is
  left to the reader. Declared as the engine's `lens` export adapter beside `jsonld`.
- `brain graph export --to ADAPTER`: an export through a declared export adapter (`tiers.yaml`, or the owner's
  `config.json` `knowledge.adapters`): its format picks the writer, its class ceiling caps `--ceiling`, and with
  `state: adapters/<id>` the file goes to `$BRAIN_HOME/adapters/<id>/<project>--<store>.<hash>.json` (two labels
  never share a file). An undeclared, refused, planned or non-export adapter, or an unknown format, exits 1 and
  writes nothing.
- A node's own files (`wi-brain-graph-file-per-item`, docs/formats.md « A node's own files »): a WorkItem, Spec or
  Milestone may live in `nodes/<id>.yaml` and the curated edges it is the source of in `edges/<id>.yaml`, which every
  engine already reads. `brain graph split [--write] [--json]` moves a store's work nodes and their edges of
  `edges/work.yaml` there (a plan, then `--write`; the same nodes and edges after, else nothing written; a cut run
  resumed by running it again), and once a type has its own files `brain item add` and the other writers of the work
  files put that type's new nodes and their edges in theirs. Split a brain once its machines run this release: an older
  engine's YAML memo (1,024 files) reads a split store from disk on each pass.
- `brain secrets status|seal|env|import|reseal`: the apps' secrets sealed in the vault, one age file per secret with
  its manifest, in two scopes (machine: `$BRAIN_HOME/vault/secrets`, sealed to this machine's device key and the
  recovery key; shared: the brain's `secrets/`, sealed to every device key and the recovery key, carried by git).
  `env` opens the names a launcher asks with this machine's device key and prints them as JSON on a pipe (a console
  is refused), each opening logged in `$BRAIN_HOME/vault/opens.jsonl` without its value; the guard refuses it in an
  agent's tool call. `import` (the old plain files into the vault) and `reseal --apply` are the owner's. A stack's
  `secrets: {VAR: name}` is opened by `brain up` into its start only. A `systemd-creds` keystore for a Linux without a
  desktop keyring (TPM2-bound when the machine has one), chosen by `BRAIN_KEYSTORE`. docs/vault.md « The apps'
  secrets » (`wi-brain-hub-bus-install-secrets-service`).
- `brain items --json` rows carry `props`, the item's props in full (`{}` without any; `wi-brain-items-json-props`),
  so a program ties items to its own parts (a map's `props.map`) without one `brain item show` per item; `brain
  serve`'s `/v1/items` carries them too. They are the brain's own graph data, printed only to the local caller, as
  `brain item show` prints them. An additive key: none of the old ones moves.
- `installer/preflight.sh`, stage 0 of a launch (`wi-brain-launch-preflight`): a POSIX script that needs only a shell
  and changes nothing (it never runs sudo, never downloads, never writes a file, and never starts `pwsh` or `gh`,
  which write into the home). It lists what a bare Linux machine lacks with the command for each: one root line for
  the system packages (ICU for `pwsh` among them) and the lingering, PowerShell and `gh` in the user's home without
  sudo, each archive checked against a sha256 the script pins. It prints the owner's gestures in order (sudo, the
  GitHub login, the installer, git's identity, the seat, the alerts pass) and exits 0 when nothing required is
  missing. The CI's `preflight` job runs shellcheck, its tests under dash, and the script in bare Ubuntu and Fedora
  containers, Ubuntu taken to ready with nothing written into the home (`packages/brain/docs/launch.md`).
- A log's fragments (`wi-brain-log-fragments`, docs/formats.md « A log's fragments », the contract `log-fragment` v1):
  once a journal's or a decision log's folder exists (`notes/journal/`, `notes/decisions/`), each new entry, and each
  line added to one, becomes a file of its own (`<id>.md`, a front matter with its `format`, `kind` and `at`), and the
  legacy file is no longer written. The writers that switch: the journal's `add`, the ADR log's `new`, the answers'
  `apply` and the close's journal line. Two lot PRs then never conflict on a log, on GitHub included. Every reader
  takes both forms in one order: the journal's `last`, the ADR log's `show`, `target` and `revisit`, `brain resume`,
  `brain digest`, `brain status`, the pins, the review's decision gate, the MCP server's decision index, an AR's ADRs,
  and research_graph's ADR coverage and stubs (a fragment's ADR node anchored at its own file, which an older engine
  also resolves). `brain check` reports a fragment the readers would misread (an error) or tolerate (an unknown key,
  kept; a newer format, read as text: a warning). Switch a brain on once its machines run this release: an older
  engine does not read the fragments.
- **A lot's leftovers, each named by a node** (`wi-brain-lot-leftovers-harvest`, format `leftovers/v1`): `brain
  leftovers check [PATH...] [--session ID] [--archive] [--draft] [--json]` reads a note's Left, Not done, Follow-up
  and For whoever continues sections and lists each point that names no existing node of the registered stores (nor a
  prop it claims set, `<id> props.<key>`), is not `now` or `none`; `--draft` prints a `brain item add` to review per
  point. `brain leftovers line NOTE` prints a report's first line (`Left: wi-a, now (1)` or `Left: none`), `brain
  leftovers sweep` checks a coordinator's whole notes folder. The close-item procedure ends a lot's note with a
  `## Left` section in that format and its report with that line. Opt-in, config.json `guards.archive_leftovers:
  "refuse"` (or `"ask"`): the guard refuses an `archive_session` (or asks the owner's card) while a note its target
  wrote leaves a point to no item; `BRAIN_GUARD_ALLOW=owner:archive-leftovers` lifts it.
- `brain ship --run --train [N]`: the merge train (`wi-brain-merge-train`). Before the one-by-one queue, the queued
  PRs that merge independently are grouped per repo and base (8 cars at most), integrated on the base's tip as GitHub
  will merge them, proved once on the train's head (the views regenerated and the store checked, the targeted tests
  `--strict`) and merged together at their own heads: no catch-up, no push and no CI run per PR. The base's tip and
  each merged tree are checked against the proved chain. A red proof bisects the train to the guilty PR, confirmed by
  a second proof (a flaky one names none); the cars before it are merged and the cars after it form the next train. A
  PR that conflicts, or whose CI has no check concluded with success (skipped or neutral only), goes one by one as
  before. `brain merge-ready --with` names the commit GitHub's merges make (`github` in `--json`).
- `brain queue` and the cockpit's queue panel list the messages addressed to the owner that no status line marks handled, `msg-<id>`, a decision (an action when the subject falls in an owner-only category), from the inbox cache (headers only, no git), in the project the message names, else its brain's, else outside; `brain msg ack ID` takes one out on every machine, `brain queue done` names that command (`wi-brain-msg-owner-queue`).
- The floor's `machines` check: under `floor.refuse`, a `git push` typed in a session that writes a machine's seat-stream branch `machines/<machine>` (a destination, a deletion, HEAD or no refspec on such a branch, a pattern that covers one) and a `gh api` write of `git/refs/heads/machines/...` are refused; only `brain msg` and `brain stream` write there, from their private repo. Several checks at once join into one (`main+claims+machines`); `BRAIN_GUARD_ALLOW=floor:machines` lifts it, the owner's (`wi-brain-floor-machine-branches`).
- `brain decision premise eval [NODE] [--write] [--offline] [--today D] [--json]`: the premises' evaluator, at zero token. It reads each checkable Assumption's `check` v1 (`node ID in S,S`; `config KEY OP V` through the key's Setting node, else config.json; `measure probe:NAME`, `ledger:cost.Nd`, `ledger:sessions.Nd` or `node:ID/PROP`; `date`; `visibility OWNER/NAME` through `gh`) to holds, broken or unknown (an unreadable or later check is unknown, never broken), and each premise edge from a decision still in force (`revisit_when` by its `when`; `rests_on` an Assumption now broken or a Setting no longer at its `holds`). `--write`, and `brain sync` (so `brain refresh`) after the Settings, record a status change dated (`props.evaluated`, `props.evidence`, `props.history`) and file each met trigger once as a revisit DDR in the decision queue (`ddr-<day>-revisit-<key>-<source>`, « Review it » recommended): nothing else changes. The report lists the judgement Assumptions by `review_by` and the watch's matches on the watchable ones; the alerts pass shows what a sync would write (source `premise`, info); `brain digest` gains a « Premises » section (the status changes of the window, the reviews due). `--json` keys v 1: `v, today, store, assumptions, triggers, judgement, watchable, counts` (`brain.premiseeval`; `docs/premises.md`; `wi-brain-premise-evaluator`).
- A machine's repos root and `brain projects clone` (`wi-brain-projects-clone`): `config.json`
  `hosts.<machine>.repos_root` (absolute or `~`) declares the folder a machine keeps the registry's checkouts in,
  undeclared the folder the registry's checkout is in. `brain projects clone [--project P] [--json]` plans each
  project's root and repo resolved against it: here (left alone, whatever the folder holds), to clone (its remote:
  the registry's `origin` with the folder's name; never printed with a user or password) or skipped (a path that
  leaves the root, an absolute one, no origin); a production checkout is not planned. `--apply` clones them, the
  shallowest first, each a normal clone on its remote's default branch (never shallow, never at a tag: the engine's
  too), into a temporary folder beside the target renamed into place, so that a cut run leaves no half checkout;
  exit 1 when a clone failed, 2 when the root is not usable or the registry's checkout is not in it
  (`docs/partial-machine.md`). An older engine reads `repos_root` as a newer brain's key (a note; an error under
  `BRAIN_STRICT`, in CI): declare it once every machine runs this release.
- `brain init --public` (and `brain project new --floor public`, which passes it): a brain whose own repo will be
  public, such as an app's brain kept in its public repo. Its files say « the owner », never the owner's name (the
  rules, CLAUDE.md, README.md, boundary.yaml, the marketplace's owner), and its stores' `schema.yaml` has no `owner:`
  line (`brain.config.owner` falls back to `identity.owner`); config.json alone names the owner, in `identity` and in
  its deny list (`wi-brain-public-check-own-ids`).
- `brain scopes --json` exports each node's class floor (`wi-brain-scopes-json-floor`): `floor`, its own
  `classes.floor` as declared, and `floor_effective` and `floor_from`, the strictest floor along its chain and the node
  that sets it (what `brain classes` resolves), each `null` without one; the document's `classes` lists the classes
  weakest first. A reader folds a confidential container from the export instead of a coarser rule. Additive keys:
  none of the old ones moves.
- `brain digest` has a « Technology watch » section before the journal: the entries `brain watch` fetched in the window, by the node their matches reached, each with its signal's action and what applying it did, and the count waiting for `brain watch match`; condensed under the budget to one line per node, then a count (`brain.watch.window`; `docs/watch.md`; `wi-brain-tech-watch-digest`).
- `brain watch score`: a WatchSignal with `props.rubric` is a broad feed; its entries that no other signal places are scored by the local model (Ollama's chat API at `$OLLAMA_HOST`, JSON out, zero Claude token), one topic scored once, the `quota` best at or above the `threshold` kept, and `brain watch match` takes a broad feed's entries only through their kept score. A model host off the machine is refused unless the egress guard's allow list names it. The watch history moves to version 2 (a `scores` table), a version 1 history stepping up at its first write (`docs/watch.md`; `wi-brain-tech-watch-rubric`).
- `brain watch fetch` reads three more sources: the arXiv API (a signal's `query` is its `search_query`, three seconds between two of its calls in a run, every author of a paper kept), Hacker News through its search API (stories at the URL they link, points and comments in the summary) and Hugging Face's public models API (an organisation's new models, one model's every revision at its commit, or a search). A source that runs the signal's query owns its entries without a term filter; a Hugging Face repo is named by its URL only; an entry by any of its authors matches a tracked author (`docs/watch.md`; `wi-brain-tech-watch-sources`).
- `brain watch`: the technology watch driven by the graph. `brain watch fetch` reads the store's active WatchSignal nodes (GitHub releases through `gh api`, RSS and Atom feeds by a conditional GET) into the project's history, `$BRAIN_HOME/watch/<project>.sqlite`, deduplicated by URL, DOI and arXiv id; once an hour per signal at most (`--force`), each call through the egress guard and the network breaker, no scheduled task. `brain watch match` attaches each new entry to the nodes that watch its signal, without a model (fetched for it, naming its repo, holding its terms, by its author): a plan, then `--apply` records the matches and applies the signal's action (`propose-item` proposes a WorkItem, `revisit-question` sets `props.open` on the watching node, never a status change; `library-record` waits for the reference library; `digest-only`). `brain watch [signals]` and `brain watch list` read them (`docs/watch.md`; `wi-brain-tech-watch`).
- `brain wave retro WAVE [--repo NAME]... [--repo-dir D]... [--since DAY] [--until DAY] [--seen] [--all] [--json]`:
  a wave measured at its close, at zero token, from git and the graph (`brain.waveretro`, docs/wave-retro.md). Over
  the PRs merged in the wave's window (from the day the wave before it was reached to its own), the rounds of merging
  the default branch into each PR's branch and the files each resolved (those a plain replay of the merge leaves
  conflicted: `git merge-tree --write-tree`, each merge driver replaced by `git merge-file`), classed log, graph,
  generated, registry, doc or code, against the wave before; the hot files and the monolith candidates (a code file
  resolved in 4 PRs' rounds or more); the CHANGELOG rounds and the ADR renumbers; the predicted surfaces of the items
  the PRs deliver against the files they touched (precision, recall); the stale startable items (over 14 days) by
  priority; the DDRs answered over 7 days ago whose items are still todo. Each threshold crossed names the lessons
  that watch it (a lesson's `props.retro_check`); `--seen` marks them seen again, once per wave (`wi-brain-wave-retro`).

### Fixes

- `brain check` no longer reports the root's `FEATURES.md` stale in a clone of a public repo (config.json
  `public.repos`): it compared the file with the full render while `brain features render --write` writes the
  public one there. The check now asks for the render the writer writes, the full render accepted too unless
  `features.public_strict`, as `brain features render` checks (`commands/_stores.py` `_features_stale`, a test).
- A coordinator's hand-over note written a moment ago is read on Windows under Python 3.10 to 3.12: there `time.time()` reads a coarser clock than the file's mtime, so the note could look a few microseconds ahead and the guards (the archive leftovers gate, the Remote Control handover) took it as not written yet. A note up to two seconds ahead is now; one hours ahead is still not read (`guards.CLOCK_SKEW_S`).
- `brain serve --parent-pid` exits with its parent even when that parent read its stderr through a pipe and took it
  along (`wi-brain-api-serve-parent-watch`): the parent watch wrote its « parent exited » line before shutting down,
  the write to the dead pipe raised, the watch's thread ended and the server ran on as an orphan, holding its port and
  the loaded graph. It shuts down first now, and its last line can no longer stop it.
- config.json's schema knows `guards.archive_waits` (a boolean, off by default; `wi-brain-archive-waits-schema`):
  0.10.0 shipped the archive gate without its key, so `brain check` and `brain config --check` refused a config.json
  that turned it on. The key is owner-only like every `guards.*` key (`brain config set` refuses it): the owner sets it
  by a reviewed PR to config.json (docs/guards.md, « The archive gate »).
- `brain brief` in a lot no longer names the lot itself as its coordinator: a lot that briefs its own task (the
  item on its task's first line, as when it refreshes its brief) and started no session itself names its live
  parent, read from the app's file of the session, its SessionStart event, else the token ledger's brief hash with
  the transcripts written since the session started read again in memory (never saved; a Linux host the desktop app
  drives remotely has no app file). Never a dead or detached link: none for a session the app detached (a
  hand-over's successor) nor for one whose parent is archived or ended; the brief then names the session itself,
  with a warning for such a lot, as when its task's first paragraph (after the background and the preamble lines:
  ultracode, the task class, the budget) names no item; a hand-over's task names none, so its live predecessor is
  never named. A coordinator, a relay that started sessions and a brief of another
  item still name the session that runs it. `brain sessions self --parent` prints the live parent's id, exit 1 with
  the reason (`brain.sessions.parent_of`, `brain.usage.task_item`, `brain.usage.fresh_rows`,
  `brain.brief.default_coordinator`, tests; `wi-brain-brief-self-coordinator`).
- The installer and the install guide on a first Linux machine (`wi-brain-install-linux-defects`): `install.ps1`
  finds the Claude Code CLI the desktop app keeps on a machine it reaches over SSH, `~/.claude/remote/ccd-cli/<version>`
  (the newest; the program itself or a folder holding `claude`), after the PATH and the app's own folder, where only
  `-Claude` found it; docs/install.md clones the engine whole into a folder named `brain`, runs the installer from the
  tag (`git switch --detach`), then puts the clone back on its default branch (a shallow clone of the tag left
  `brain status` with `no default branch`, in a folder no registry names; the release step moves the new lines); the CI
  tests the engine's floor to Python 3.14 (research-graph on 3.10 to 3.14, the brain command on Linux on 3.12 and
  3.14), where a Linux server's system Python already was.
- `brain check --public` and the public commit guard let a public brain's own decisions pass
  (`wi-brain-public-check-own-ids`): an ADR's or a DDR's id and an ADR's title held by a store that lies inside a
  checkout of the public repo itself (an own project's `notes/graph`, pushed with it) are public already, so they pass
  in that repo, and its commit guard accepts a new ADR; the store of an own project beside the repo (the private brain
  that decides for a public engine) stays private, and an id another store holds too is still refused
  (`brain.privateids.published_stores`).
- A denied term inside a longer public name passes: `acme` inside `acme-tools` once `acme-tools` is in
  config.json `public.public_names` (or is the name of a `public.repos` entry), in every spelling of its separators; the
  bare term and a term longer than the public name are still refused, by the check and the commit guard alike
  (`brain.public.Rules.denied`).
- The engine's renderings name no item of its own backlog: the Claude hooks' comments (`plugins/<plugin>/hooks/*.sh`
  once rendered) and the header of `notes/scopes_graph.md` no longer cite `wi-brain-...` or `les-brain-...` ids, which
  a public brain's check refused as another project's private ids (a test reads the hooks and the templates).
- The push guard `merges:stale` no longer runs a branch that carries merges of main past the push's 25 s deadline.
  On 2026-12-09 such a branch was refused 8 times in a row on a loaded Windows machine. Three costs are bounded:
  - The walk of the branch's merges stops at the newest one that brought the base in, with each merge's parents read
    in the same call. Its git calls no longer grow with the merges: 40 merges cost 107 calls, now 26.
  - A store's node file is read item by item, so only the nodes main changed are parsed. A file of another shape is
    still parsed whole, for instance an id that is not a plain word. Measured on a 2.5 MB `work.yaml`, a push's check
    went from 2.0 s to 0.4 s.
  - The fetch of the base gets what the deadline leaves past 8 s, 20 s at most. Under 1 s it is not run. Its time is
    the exec event's step `merges:fetch`.

  A base the guard could not refresh no longer passes as if fresh, whether no time was left or the fetch failed or
  timed out. The guard refuses with « git fetch origin main, then push again within 60 s ». When it cannot fetch
  itself, it reads this checkout's FETCH_HEAD if that is under 60 s old (`mergecheck.py`, `guards.py`; tests in
  `test_merge_stale_guard.py`).

### Changes

- The token ledger's scanner (`brain.usage`) runs in steps, every one of its functions at complexity 15 or under:
  `commands` 27 -> 6, `Scan._use` 26 -> 8 (a shell call and another tool's apart), `Scan.row` 23 -> 13 (the brief
  read from the first prompt in `brief_of`), `phase_of` 21 -> 6 (one call's phase in `use_phase`), `Scan._flush` 20
  -> 10 (a priced message, a context reload and the session's start apart), `Scan._user` 20 -> 15 (the owner's prompt
  apart), `Scan._assistant` 19 -> 11 (a new message priced apart). The shell readers (`commands`, `phase_of` and their
  patterns) move to the new `brain.usage_shell`; `usage.commands` and `usage.phase_of` stay, the same objects
  (`usage.py` 986 -> 939 lines). `brain record backfill`'s `run` 65 -> 8 (a run's state and its steps), every
  function of `brain.backfill` at 12 or under. The behaviour is unchanged: the ledger rows of 930 sessions, and the
  phase and programs of every tool call they hold, are byte-identical before and after; so is every AR and SR
  `brain record backfill --update` would write from them (11,342 ARs, run back to back with git's lookups given the
  time they need), but for a session live during the runs, whose three actions its hooks recorded in between
  (`wi-brain-engine-debt`, batch 10).
- Tests no longer fail under a loaded machine (the suite under `-n 8`): the code index's stand-in server is given a
  deadline it meets when it answers (`test_cbm`), guard.sh's pre-filter a deadline against a hang rather than a
  measure (`test_no_agent_decrypt`, `test_guards`), the new brain's harness its own pytest (none of the running
  worker's settings, its temp folder under the test's, a deadline against a hang: `test_project_templates`), the
  stand-in servers of the code index and of xerj write their state file atomically (a server killed at its deadline
  left a torn file: `test_xerj`, `test_cbm`); the YAML
  memo's capacity is tested in research-graph's own suite, where it is the checkout's, not in brain's, where a venv
  may hold the pinned research-graph (`test_graphsplit`).
- Optional, each off until you turn it on; the ones that write what an older engine misreads wait until every machine
  runs this release. Each new `config.json` key below is unknown to an engine up to 0.10.0, which notes it in read
  mode and refuses it in strict mode (`BRAIN_STRICT`, as a CI runs it): declare it once every machine and the
  brain's CI run this release, or that CI's `brain check` fails on config.json.
  - `config.json` `guards.generated: true` turns on the generated guard (a session's commit of a file the views' one
    writer writes is refused); `views.paths` (globs from a project's root, such as `AGENTS.md` and `.agents/`)
    declares more such files, for the guard and for `brain views`.
  - `config.json` `guards.archive_leftovers: "refuse"` (or `"ask"`) turns on the leftovers gate on `archive_session`.
  - `config.json` `hosts.<machine>.repos_root` declares where a machine keeps the registry's checkouts, for `brain
    projects clone`; an engine up to 0.10.0 notes it, and refuses it in strict mode: declare it once every machine
    runs this release.
  - `config.json` `knowledge.adapters` as a mapping `{id: declaration}` declares the owner's graph adapters (the list
    of names it took before still holds); an engine up to 0.10.0 refuses the mapping: declare it once every machine
    runs this release.
  - `config.json` `coordination.stream` and `brain msg key init`, then `brain msg key add`, turn on messages between
    machines (`brain msg`): each machine's public keys declared, the stream on a private planning repo's remote (a
    public one is refused). The SessionStart hook fetches the stream only once this machine has read it.
  - `projects.yaml` a stack's `secrets: {VAR: name}` (with `brain secrets seal`) gives a stack its app secrets at
    `brain up`; an engine up to 0.10.0 refuses the key, in read mode too, and with it the whole registry of stacks
    (`brain check` fails, `brain up`, `brain down` and `brain health` refuse every stack): declare it once every
    machine runs this release.
  - Creating `notes/journal/` or `notes/decisions/` switches that log to one file per entry; an engine up to 0.10.0
    does not read those files: switch once every machine runs this release.
  - `brain graph split --write` moves a store's work nodes into their own files; an engine up to 0.10.0 still reads
    the store, slower: split once every machine runs this release.
  - `research_graph layers add settings --write` on a store made before this release declares the `Setting` type
    (`brain init` now declares it), so that `brain sync` writes its Setting nodes.
  - `brain ship --run --train` merges the queued PRs as trains; one by one stays the default.
- What the first `brain sync` does by itself, in a brain's own root: where its store's premises can be evaluated (an
  Assumption's `check`, a `revisit_when` edge's `when`, a `rests_on` edge's `holds` on a Setting) from a decision
  still in force, it records each Assumption's status change and files each met trigger once as a revisit DDR in the
  decision queue, never changing the decision itself; commit them by a PR like the rest of a sync's output.

## 0.10.0 — 2026-12-09 — the graph lot: tech and concept layers, compiled content, one writer of views, claims released on merge, the archive gate

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then `brain release apply` instead. Until then the
   commands this release adds are not there (`brain serve`, `brain tech`, `brain graph export`, `brain views --pr`,
   `brain rules explain`). Do it on every machine before a brain writes what only 0.10.0 reads: the registered
   `queue` schema changed (its `ask-...` entries, the questions a session still waits on).
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered (`inject-level.sh` when
   `compiled.on` is set).
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`); by hand,
   `brain check --public --history` in a checkout they skipped, before its next push.
4. **Write the views after a hand merge**: lot and project PRs no longer carry the default branch's views, so whoever
   merges by hand runs `brain views --pr` after a batch of merges (`brain ship --run` and the answers lane do it
   themselves); until then `brain check` on the default branch names the stale views.

Optional, each off until you set it in `config.json`: `guards.archive_waits: true` (the archive gate),
`compiled.on` (the compiled content). With claims on, set `coordination.claims` the same on every machine: the
release of a claim on merge is each machine's. Nothing to run for the rest.

### Added

- `brain serve`, the brain's resident read API on loopback, the public contract `brain-api/v1` (`brain.readapi`,
  `schemas/brain-api.schema.json`, docs/serve.md; `wi-brain-api-serve`). `GET /v1/health`, `/v1/projects`,
  `/v1/items`, `/v1/items/<id>`, `/v1/queue` and `/v1/decisions/pending`, each `?project=<id>`, answer the command's
  own `--json` document in an envelope `{v, generated_at, project, source_mtime, data}`. Each project's graph is
  loaded once and its answers kept until its files change: a kept read takes milliseconds instead of a command's
  seconds. It is read only, loopback only, and needs the machine's token (all but `/v1/health`). A foreign Host,
  Origin or Sec-Fetch-Site gets 403, and it sends no CORS header. A project of the personal sphere is refused until
  its structure view lands. `--parent-pid` makes it exit with the process that started it. `brain health ipc` probes
  its default port, 8792.
- **The archive gate** (`wi-brain-archive-gate`, `wi-brain-queue-session-asks`): `brain.asks` reads, at zero token,
  the question a session still waits on from the owner (its wrap-up's ask, an open question tool, a closing question)
  from its transcript, cleared only by the owner's own message (`turnOrigin: human`, the app's reminders taken out) or
  by a later wrap-up in a turn another session's message started (a relayed answer). With config.json
  `guards.archive_waits: true` (opt-in, off by default), the guard refuses `archive_session` while its target waits on
  the owner (that question, a PR neither merged nor closed, a DDR it asked still pending), saying what waits and how
  to go on; `BRAIN_GUARD_ALLOW=owner:archive-waits` lifts it. `brain handover check` names a child's unanswered
  question and tells to detach it rather than archive it. `brain queue` lists the unanswered questions of the live
  and archived sessions of the last `--days` days (`ask-...` entries, `brain queue done` clears one) and `brain next`
  ends with them (`--json`: `session_asks`).
- A claim is released on merge (`wi-brain-claims-release-on-merge`): once an item is closed on main, `brain close ID
  --pr "repo #N" --write` takes down its claim, and the merger (`brain ship --run`), after `gh pr merge` in the repo
  that holds a project's graph, the claims of the items the merge closed; any seat's, whatever its lease (a claim
  taken after the merge stays). `brain close --json` gains `claims`. With claims off nothing changes; claims on or
  off is each machine's, so set `coordination.claims` on every machine; a remote that cannot be read is said and
  stops neither the close nor the merge.
- **The compiled content** (`wi-brain-compiled-content`, opt-in `config.json` `compiled.on`): a detached job at
  each session end (`brain rules compile` now) writes the snapshot of main's rules (`<BRAIN_HOME>/content/current`,
  fetched, never the working copy) and each level within its cap and the session's budget (`<BRAIN_HOME>/compiled`);
  the session start reads only those files, in bash builtins, offline the last state with one line saying so; one
  hook per level (global, machine, project-on-machine: `inject-level.sh`); over the budget the preferences are held
  out to an index, a lock or a guardrail never; a subagent gets the locks, the guardrails and the machine's facts.
  `brain rules explain` says what is injected and why (`--check` fails over the budget), and `brain status
  --machines` lists each machine's heartbeat, in counts only.
- The concept layer's writers' door: `brain item link`, `brain item add` and every writer of the store's edges refuse an edge that breaks its type's prop rules (the store schema's `edge_props:`: an `analogous_to` without its `strength`, a formal one without its `mapping`), and write nothing; `brain schema diff` reads a new edge prop rule as a narrowing (`docs/concepts.md`, `wi-brain-concept-layer`).
- `brain graph export --format jsonld` (`wi-brain-graph-export-jsonld`, the first graph adapter slice): a graph store
  as one JSON-LD 1.1 document, the format `brain-graph-jsonld` v 1 (docs/graph-export.md, docs/formats.md), the
  standard library only. Its context is in the document, local (`brain:`, `node:`, `prop:` under `urn:brain:`, never a
  public address), with schema.org, SKOS and PROV-O where they mean the same thing (a title `schema:name`, `aliases`
  `skos:altLabel`, `produced_by` `prov:wasGeneratedBy`); each node once with its `@type`, fields and props, each edge
  a property of its source pointing at an `@id` (every edge of a node pair kept; an edge's props left out, counted).
  `--select` takes ids, aliases or `type:T`, `--hops N` the neighbours; `--out` writes the file whole. A store above
  the class ceiling (`private` by default, `public` on demand; never confidential, sealed or secret) is refused,
  exit 2.
- `brain tech add|limit|why|alternatives|deps|dependents|rings`: the technology layer of a store, a Technology node and its edges written with every target checked first, a limit as an Assumption reached by `limited_by`, the readers at zero token, and the rings view `tech_rings.md` that `brain sync` writes beside the store's board and `brain check` names when stale (`docs/tech.md`, `wi-brain-tech-graph`).
- `brain views --pr [--no-merge] [--json]`: the one writer of the default branch's views end to end, for whoever
  merges, from any checkout of the repo: a worktree of its own at `origin/<default>`'s tip, `brain views --write
  --commit` there, its commit pushed on `chore/views-<date>-<tip>`, one PR opened and merged at that head
  (`gh pr merge --match-head-commit`), written again from the new tip when a merge lands meanwhile (three rounds at
  most), the worktree and its branches removed. `brain ship --run` runs it once per repo with a graph store after its
  merges (`views` in its report; one not written makes its exit 1), and so does `brain decision answer --captured`
  once its PR merged. Their own commits carry no view: ship's catch-up puts the views back as main has them
  (`brain.views.take_base`), the answers lane unstages them (docs/views.md, « The merger's step »;
  `wi-brain-views-single-writer`).

### Fixes

- A partial machine, with only some of the registry's projects (`brain.partial`, docs/partial-machine.md): `brain check`, `sync` and
  `refresh` say once which projects are not on this machine; `brain check` sets aside an edge to an id no store here
  holds and that bears an absent project's name (and no longer present project's name over it) as « not on this
  machine » instead of an error (a typo or an alias of the store's own node is still one), while `brain check --all`
  stays strict (`wi-brain-check-partial-machine`);
  `brain sync` no longer rewrites the graph's views (it wrote « Not derived » over the module map) of a store whose
  graph does not load because an edge names an id no store here holds, still writes the views that do not read the
  graph, and fails only when such an id is not an absent project's; a store that does not load for another reason (an
  edge to an alias of its own node among them) is synced as before (`wi-brain-sync-partial-machine`); the links graph keeps the previous links of a repo whose checkout
  is not here instead of dropping them, and says a repo whose main is behind origin's (pull it first); `brain projects
  --absent` and the installer's plan (its `clones` step) list the sibling clones a second machine lacks
  (`wi-brain-refresh-missing-repo`).
- A lot's PR carries its decision stubs again (`notes/graph/nodes/_generated_decisions.yaml`, `brain.views.CARRIED`):
  `brain views --unstage`, `brain gate`, `brain ship`'s catch-up and the answers lane left it to the writer, so a PR
  that added an ADR merged a graph that did not load (its `decided_by` edges named a stub main lacked) until
  `brain views --pr` ran (`wi-brain-views-single-writer`).
- `brain views --write --commit` no longer reports « 0 file(s) changed » and commits nothing after a run whose check
  failed: each run keeps the files it wrote, with their digest, in the worktree's git folder, and the next run commits
  those still as it left them (`wi-brain-views-single-writer`).

## 0.9.0 — 2026-12-07 — The 1.0 release candidate: several seats on one brain (seat, pre-push guard, one merger, claims and the planner reading them), views kept out of lot commits, the egress guard, guard-asked DDR ids unique across the registry

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then `brain release apply` instead. Until then the
   commands this release adds are not there (`brain seat`, `brain prepush install`, `brain claim`, `brain claims`,
   `brain views --unstage`). Do it on every machine before a brain writes what only 0.9.0 reads: the registered
   `event` and `sr` schemas changed, and a session record now carries its seat and account.
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered (the Stop hook renews the
   session's claims when `coordination.claims` is on).
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`); by hand,
   `brain check --public --history` in a checkout they skipped, before its next push.
4. **Install the pre-push hook** on every clone: the planning brain's installer does it (`install.ps1 -Apply`, its
   prepush step); elsewhere `brain prepush install`. It refuses a push to `main` or `master` and a force push
   outside `refs/claims/`.
5. **Declare this machine's seat** once, if it runs more than one account or harness: `brain seat set <alias>`, then
   `--apply` (the aliases are yours; never an e-mail). A machine with one seat needs nothing: an old row reads as its
   default seat.
6. **Several seats only**: once every machine runs 0.9.0, name the machine that merges (`merge.merger` in
   `config.json`). Claims turn on by themselves on a machine that declares a second seat (`coordination.claims`
   unset); set it to `on` or `off` only to override. One seat leaves both unset: nothing changes.

Nothing to run for the rest.

### Added

- The planner reads claims (`wi-brain-claims-planner`): with `coordination.claims` on, `brain next`, `brain wave plan`
  and `brain brief` read the project's claims through `brain claims`' cached list (`brain brief` fresh). An item another
  worker holds (another seat, or another session of this seat) whose lease runs is skipped: out of the startable
  items, the quick wins, the quick-win slot and the lots, listed as « claimed by another worker » with its seat, lot and
  lease; a lot whose item waits on it waits too. A stale claim leaves the item planned, named with `brain claim --break
  ITEM`. `brain brief` refuses a held item (exit 1), says the claim and the `brain claim` line the lot runs first, and
  fails closed when the claims cannot be read (exit 2); `brain next` and `brain wave plan` then show the plan degraded
  with the reason. `--json` carries `claims` (`brain brief`: `claim`). Off (config.json `coordination.claims` off, or
  unset at one seat), nothing is read and the text printed is unchanged; the `--json` keys are there, off or empty.
- Claims across seats (`wi-brain-claims`): `brain claim ITEM... [--lot NAME] [--branch B] [--note TEXT]` claims items
  for this session's seat as create-only refs `refs/claims/<project>/<item>` on the planning repo's remote, each a
  root commit holding `claim.json` (`claim/v1`); all or none, the holder named when an item is taken. `--renew`,
  `--release` (this session's claims without ITEM) and `--break` (a claim whose lease has run out) move or delete a
  ref from the sha it holds, each a compare-and-swap. `brain claims [--all] [--fresh] [--json]` lists them, cached a
  minute. A 6 h lease (`--lease-hours`), renewed detached by the Stop hook once half of it has gone. config.json
  `coordination.claims` (`on`, `off`; owner-only; set it once every machine runs this release); unset, on from two
  seats declared on this machine, off with one: nothing changes at one seat. On, claims fail closed (no seat, an
  unreachable or refusing remote: exit 2); a public planning remote is refused. Under the floor, a push under
  `refs/claims/` typed in a session, or a `gh api` write of one, is refused (check `claims`).
- The engine's dependencies are locked by hash (`wi-brain-dependency-lock`, threat T27): `packages/brain/locks` holds
  one lock per group (`base`, `tui`, `lint`, `ci`), every package pinned with the sha256 of each of its files, for
  Windows and Linux and Python 3.10 and later. `install.ps1 -Apply` and `brain update` (in place and into a slot) read
  the lock at the tag they install (at the commit its signature verified), install it with
  `pip install --require-hashes`, then research-graph and brain from git with `--no-deps --no-build-isolation`, then
  run `pip check`; the plan says `lock     ...`. The stranger test's harness (`installer/stranger_test.py`, which the
  CI's `compat-prev` and `harness-controls` run) installs the same way, from the lock at its ref or of its checkout.
  A tag before v0.9.0 carries none and installs as before, said unlocked; from v0.9.0 on a tag without its lock is
  refused, whatever `engine.verify_tags` says. The CI's actions are pinned by commit sha with their tag in a comment,
  every CI install comes from the lock, and the new `supply-chain`
  job (`installer/deps_lock.py --check`, the standard library alone) refuses a PR that adds an unpinned action, a
  `pip install` outside the lock, or a dependency the lock does not hold; `deps_lock.py --refresh` (uv) rewrites the
  locks (docs/release.md, « 1. Before the version PR »; docs/install.md).
- The egress guard (`brain.egress`, `wi-brain-egress-guard`, threat T20; docs/guards.md, « Egress »): under config.json
  `guards.egress.on: true` (off by default), an outbound call that carries the brain's private content to a
  destination outside `guards.egress.allow` gets the owner's card (`guards.egress.mode: ask`, the default), a refusal
  (`refuse`; override `BRAIN_GUARD_ALLOW=egress`) or a note (`warn`), each recorded in the guards ledger (guard
  `egress`, check `content` or `repo`). Outbound: `WebFetch`, `WebSearch` and the MCP tools of no local server
  (through the new opt-in hook `egress.sh`, registered only when the key is on), and in a shell call `curl`, `wget`,
  httpie, `xh`, `Invoke-WebRequest`, `Invoke-RestMethod` and `gh gist create|edit`, with the files they upload; a
  `git push` of a registry repo to a remote outside the registry. Private: a secret, an id of the personal graph or an
  ADR's title (`brain.privateids`), a passage of 8 words of the owner's rules or notes (`brain.privatetext`), a file
  whose store's class keeps it from the `third-party` exit (`brain.classes`). New config.json keys `guards.egress`
  (`on`, `mode`, `allow`, `local`) in `config.schema.json`.
- Each Python run's exec event says who ran it and what it cost the machine (`wi-brain-exec-event-enrich`):
  `session_id` (the agent session's), `ppid`, `cpu_time_s` (the process's own CPU seconds) and `peak_rss_mb` (its
  peak resident memory), read once at the run's end. Four optional keys of `event.schema.json`, still `v: 1`: an
  older engine reports them as unknown and reads the run, and a reader takes a missing one as unknown, never 0. The
  read costs ~12 ms on Windows, shown in a hook's `usage` step and kept out of `duration_s`.
- `brain prepush install [--repo R]... [--apply]` (`wi-brain-main-prepush-guard`): a `pre-push` git hook, for every
  harness that runs git, refusing a push to `main` or `master` and a non-fast-forward push outside `refs/claims/`;
  the plan, `--apply` writes it (another tool's hook is never overwritten); `brain init` writes it in a brain that is
  already a git checkout. `brain check --history [--since DAY]`, without `--public`: the audit that every
  first-parent commit of the default branch came from a pull request (a merge « Merge pull request #N » or a squash
  naming its PR), exit 1 for any other.
- `brain sample [--for D] [--every S] [--out FILE] [--json]` and `brain sample --read FILE` (`wi-brain-sample-manual`):
  the machine sampled every S for D, one JSON line a sample of the new format `sample` (`sample.schema.json`, v 1):
  the CPU and its busiest core, the committed and available memory, each fixed drive's free space, the disk and
  network I/O, and one process snapshot (the top 5 processes by CPU and by memory with their ancestors, names only);
  then the peaks and what was on top of the CPU. On Windows the snapshot is one `NtQuerySystemInformation` call
  (~0.02 s for 650 processes). A measure that cannot be read is left out, never 0; a reader skips a key it does not
  know.
- The seat, `{machine, harness, account}` written `<machine>/<harness>/<account>` (`wi-brain-seat-identity`):
  `machine.json` gains an additive `seats` list (each `{account, harness, provider, plan, default}`, the account an
  alias, never an e-mail address); a session takes the default seat unless `BRAIN_SEAT` picks another. `brain seat`
  prints this machine's seats and the session's; `brain seat set ACCOUNT` prints the plan and `--apply` writes
  `machine.json`, the owner's gesture (refused from an agent's shell). Session records gain `seat` and fill `account`
  from the seat (after `BRAIN_ACCOUNT`, before config.json `usage.accounts`); quota readings gain `account`; a record or
  a reading from before seats reads as the machine's default seat.
- One merger across machines, central mode (`wi-brain-ship-lock-repo`): config.json `merge.merger` names the machine
  that merges. On any other machine `brain ship PR` writes a ship request (the label `brain-ship` on the PR),
  `brain ship --run` refuses to start, `brain merge-ready` warns, and the guard refuses `gh pr merge` and `gh api`
  PUT on a pull request's `/merge` (`merges:merger`). The merger's `brain ship --run` queues the registry's ship
  requests first. Without the key nothing changes.
- `brain boundary --staged` and the commit guard's `public:boundary` check (`wi-brain-staged-boundary-check`;
  docs/guards.md, « The boundary at the commit »): what the next commit records (the git index against HEAD, added
  and renamed files included, a repo with no commit yet too) is judged by `boundary.yaml`'s rules before the commit,
  where `brain check` read it only once committed. Refused: a staged file no rule classifies, a staged engine file
  that gains a denied term of `public.deny` against its HEAD version, two engine files with one target, and, when
  `boundary.yaml` is staged, its rules' errors; the rules come from the `boundary.yaml` the commit records. The guard
  runs it on a session's `git commit` in any checkout with a `boundary.yaml` (with what the call's `git add` and
  `commit -a` take from the working tree; override `BRAIN_GUARD_ALLOW=public:boundary`); in a terminal, one line in
  `.git/hooks/pre-commit`: `exec brain boundary --staged`.

### Fixes

- A test that runs a file by its path is linked without a waiver (`wi-brain-retrofit-brain-unwaive-tests`): a file a
  CodeRef names that is no unit of the audit (a script under `docs/`, a saved workflow's JavaScript) takes the tests
  named after it or that run it, so the node `implemented_by` that CodeRef is `tested_by` them and `test.links` no
  longer flags them. A module loaded from its path (`spec_from_file_location`) counts as run, as `runpy` did, and a
  `.js`, `.mjs` or `.cjs` path counts as a script's. A JavaScript or TypeScript file of a test folder that is not
  named as a test and declares no `it(` or `test(` case is a helper (a harness), no longer a test module that
  `test.links` asks a node to be `tested_by`.
- The DDR id `brain queue add` derives from the title now carries the project (`ddr-<date>-<project>-<title>`), so
  that two projects putting the same command to the owner on one day no longer get one id: two projects'
  guard-refused `install.ps1 -Apply` (« <owner>'s alone (install) ») did, and the registry's check
  (`brain check --all`) refused it. A name that is the start of another registered name, or started by one, adds a
  short hash of itself; a folder outside the registry, its name and a short hash of its path. Both paths the guard
  gives, `--guard <ref>` and the hint's `--title`, pass the same id builder; `--slug S` keeps naming the id as given,
  and the ids already written are kept (`wi-brain-guard-ddr-id-scope`).
- `brain views --reset` puts back a view rewritten with other line endings: under `core.autocrlf` a view checked out
  with CRLF and rewritten by `brain sync` with LF was no change to `git diff HEAD`, so `--reset` left it and
  `git merge` of the default branch still stopped on it (`wi-brain-lot-views-unstaged`).
- `brain release apply` no longer stops at the installer's link step on Windows
  (`wi-brain-release-apply-launcher-swap`; seen at 0.7.1 and 0.8.1). pip's launcher is a zip archive Python runs
  from `sys.path[0]`, and the first `importlib.metadata` lookup kept it open for the process's life, so a brain
  started from `<BRAIN_HOME>/bin/brain.exe` (the apply, `brain update`, an MCP server, the cockpit) held the very
  launcher the installer swaps: neither replaced nor renamed, Set-Launcher failed after its retries. `brain` now
  drops the launcher from `sys.path` on import, and Set-Launcher (and `brain update`'s own swap) leaves a launcher
  still held, by an older engine, as `brain.exe.new` and says `pending` instead of failing: the one in place runs
  the same venv, and the next `-Apply` swaps it in (docs/release.md, « 4. The pin and the machines »).
- `brain sync`, so the one writer `brain views --write`, writes the root's generated README again with the other views
  (`wi-brain-retrofit-brain-readme-generated`): an opted-in README's facts (the features recap, the graph's specs,
  ADRs and milestones) move with the graph, and `brain check` holds it to the render on the default branch, an error
  under `views.strict` that nothing regenerated. A hand-written README is never replaced (its first render stays
  `brain docs render --write --force`), a `readme.yaml` that breaks its schema writes nothing, and another repo's
  README is still written with `brain docs render --repo`.

### Changes

- Three complexity hotspots outside the inventory are split into steps, every new one at complexity 15 or under,
  the behaviour unchanged: `links.derive` (114 -> 8: the docs and their sections, the units' tests, the Test nodes,
  the tested_by edges, the workflows and their steps), `forecast.summarize` (96 -> 8: per item, milestone, loose
  items and backlog, the gates, the deferred work, the capacity, the error and the scope) and `cost.table_of` (88 ->
  5: one builder per `brain usage --by` dimension, those that read the ledger's rows alone moved to the new
  `brain.usage_tables`, which keeps `cost.py` under 1000 lines); the generated links of a store and of another repo,
  every `--by` table and the forecast's JSON are byte-identical before and after (`wi-brain-engine-debt`, batch 7).
- `brain.forecast` (1561 lines) is split by its steps into `brain.forecast_settings` (the method's constants and
  settings), `brain.forecast_inputs` (the model's inputs), `brain.forecast_sim` (the futures and the event queue),
  `brain.forecast_summary` (the result) and `brain.forecast_text` (the text, the critical chains, the status line);
  `brain.forecast` keeps every name as the same object, the saved files and the entry points (274 lines). Its
  complexity hotspots run in steps, every function of the six modules at complexity 15 or under: `gather` 69 -> 8,
  `simulate` 68 -> 6, `render` 47 -> 3, `_schedule` 28 -> 2 (its event queue a class), `waiting` 24 -> 11,
  `capacity` 20 -> 8, `calibration` 18 -> 7, `flow` 17 -> 10. The behaviour is unchanged: the model, the JSON, the text, the critical chains, the
  status line and the queue's slips are byte-identical before and after on the registered stores and on 150 random
  models with gates, DDRs, actions, deferred items and several milestones (`wi-brain-engine-debt`, batch 8).
- `brain.cost`'s complexity hotspots run in steps, every one of its defs at complexity 15 or under: `_render_table`
  36 -> 4 (one renderer per table shape), `actual` 33 -> 9, `target_of` 30 -> 2 (an item's target and a brief's
  apart), `Ledger.__init__` 29 -> 7, `report` 28 -> 11, `items_of` 21 -> 12, `_similar` 20 -> 7, `review` 19 -> 8,
  `audit` 19 -> 13, `render_audit` 17 -> 12, `explain` 17 -> 2; `brain cost`'s command (`cmd_cost` 35 -> 3) one step
  per subcommand; `brain.links`' `hook_scripts` 24 -> 10, `cases` 20 -> 9 and `testpaths` 16 -> 11. `brain usage`'s
  report text moves to the new `brain.usage_text`, the tables' constants to `brain.usage_tables` (`brain.cost` keeps
  every public name as the same object, `render_report` and `sources_line` among them; 951 lines, under 1000). The behaviour is unchanged: every `brain usage --by` report
  (JSON and text), every estimate, review and audit, and the `brain cost` command's output are byte-identical before
  and after on a frozen ledger of 830 sessions and frozen stores, as are the Hook scripts, test cases and testpaths of
  every registered repo (`wi-brain-engine-debt`, batch 9).
- A lot's branch keeps its generated views out of its commits by default (`wi-brain-lot-views-unstaged`): on a
  branch of a repo with a graph store, `brain gate`'s clean step runs `brain views --unstage` on the views `git add`
  staged and fails on one still staged, no longer counts a view changed in the working tree only as left out of
  HEAD, and names the views the branch committed since the base; its views step passes when `brain refresh`
  rewrote only views; a branch behind its base is told `brain views --reset && git merge BASE`. `brain collisions`
  hides a branch or worktree idle 7 days with no live session behind a count (`--stale` shows it; `--json` lists it
  under `stale`), and `brain brief` with it.

## 0.8.1 — 2026-12-06 — wave s12: the doors to freeze before 1.0 (registry ids, task fields, node aliases, the release after 1.0, workspaces), brain config settings contract, Windows CI flakes fixed

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then `brain release apply` instead. Until then the
   commands this release adds are not there (`brain config list | get | set | unset`, `brain item alias`,
   `brain task`, `brain workspace explain`). Do it on every machine and in the brain's CI before a brain writes what
   only 0.8.1 reads: a registry entry's `lineage` or a tombstone's `repos:`, and the `life` pack in `packs.yaml` (an
   older engine refuses each, the pack in read mode too).
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered: `guard.sh`'s backstop that
   reads the floor beside the Python and decides by 29 s (until then a loaded Windows machine can take the decision
   past `hooks.json`'s 30 s, where the call goes through unjudged), and the new SessionStart hook `workspace.sh` (the
   workspace banner and the active packs' rule deltas). A machine whose floor is locked runs the guard the lock wrote
   until the owner writes it again (`brain floor lock --apply`, elevated), then restarts the sessions.
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`: each local
   checkout of `public.repos` in the registry); by hand, `brain check --public --history` in a checkout they skipped
   (uncommitted work, named in their output) or outside the registry, before its next push.

Nothing to run for the rest.

### Added

- `brain config list | get | set | unset` (`wi-brain-config-settings-contract`): `config.json`'s settings contract,
  the shape of the apps hub's `hub.ps1 config`, for a settings app that reads and writes the brain's settings only
  through the engine. `list` and `get` give each key of `config.schema.json` its value, default, source, kind,
  allowed values and purpose, a personal value masked; `set` is a plan, `--apply` types the value, checks the whole
  file as it would be (`brain config --check`), writes `config.json` in its own layout (key order, indentation, line
  endings, BOM, non-ASCII) and logs the change to `<BRAIN_HOME>/ledger/config-<yyyy-mm>.jsonl`; `unset` puts a key
  back to its default. Scalar keys only; the owner-only keys (`identity`, `floor`, `guards`, `secrets`, `vault`,
  `public`, `engine.pin`...) are refused, listed as data in `schemas/config.settings.json`. `brain config`,
  `--json`, `--keys` and `--check` are unchanged.
- The typology catalog gains `life`, a person's own life (its areas, goals and next actions; the Vision's K1 and
  K2), with a `career` sub-profile, and the engine's `life` pack: its clause of done `owner-marks-done`, whose
  evidence `owner` makes `brain item close` require `--evidence owner` (a PR does not prove it), the owner's own
  mark, refused in an agent's session, which may not drop such an item either. `brain close --pr --write` and
  `brain wave close-merged --write` leave it open, said in their plan (`left to its owner`). `brain item clauses`
  names it (`wi-brain-life-typology`). A brain takes the `life` pack (`packs.yaml`, `life: {from: engine}`) only
  once every machine and its CI run this release: an older engine refuses a pack `from: engine` it does not ship,
  in read mode too.
- Node aliases (`wi-brain-node-aliases`): a graph node's id is frozen once written and its other names go to
  `props.aliases`. `brain item alias add ID NAME...` writes them (a name another node answers to, case and separators
  folded, is refused); `brain item alias rm ID NAME` takes one away only once no node, edge or DDR names it. Every
  `brain item` command, `brain adr show` and `brain spec show` read an alias as its node's id with a note;
  `brain item set ID id=...` and `brain item add` of a name another node answers to are refused; `brain wave rename`
  writes the old id to `props.aliases` as well as `props.renamed_from`, and the wave plan resolves both.
- Project lineage (`wi-brain-project-lineage`, spec-brain-project-ids ID-2): a registry entry's `lineage`, a list of
  events (`merged_into`, `split_into`, `split_from`, `became`, each with `at` and `adr`), says where a project went;
  `brain check --all` checks its shape, its targets (registry ids), its status and a merge chain; `--project` on a
  merged tombstone runs as the project it was merged into, with a notice, and a split, became-process or archived one
  is refused naming its fate; `brain projects` (and `--json`: `lineage`, `fate`) and `brain scopes` show it. A
  tombstone may keep its `repos:`, read for their names only, so a retired private project's repo names stay in the
  deny feeds. A store whose schema declares the type `Project` gets from `brain sync` a node per registry entry and
  scope container (`project-<id>`, `brain.projectnodes`) with `part_of`, `spans`, `merged_into`, `split_from`,
  `became` and `decided_by` edges; `brain check` says when they are stale. Readers note a single mapping and an
  unknown kind or key (strict, CI: errors); an older brain refuses `lineage` and `repos` on a tombstone.
- `docs/release.md` has a « Rollback » section: the steps the rollback drill of 2026-12-01 proved to go back to the
  tag before the pin (check that it reads the brain, a venv at the tag, the pin and the shim's `PIN` moved back by
  hand, `brain sync`, `brain check` and `brain record check` with it, the machines, the way forward with
  `brain release pin`); `brain release pin`'s refusal of a tag before the pin points at it,
  `docs/release.md#rollback` (`wi-brain-rollback-runbook`).
- The task fields (`wi-brain-task-fields`): `due`, `scheduled`, `start`, `every`, `area`, `context` and
  `waiting_for`, optional props of a WorkItem or a Milestone, checked by `brain check` on a task (an item whose
  kinds take the owner's clause of done, or that recurs; a value outside the grammar a note in read mode, an error
  in strict mode). `brain task add | done | defer`, the
  owner's short form, refused in an agent's session: `done` closes with the owner's evidence and writes a
  recurring task's next occurrence as a new item (`recurs_from`). `docs/formats.md` (« Task fields ») maps them
  to Obsidian Tasks and RFC 5545 VTODO.
- The workspace resolver (`wi-brain-workspace-explain`): `brain workspace explain [--project P] [--item I] [--agent A]
  [--machine M] [--refresh] [--json]` prints, at zero token, what a session of a project gets — its typologies (an
  item's `props.typology` narrows the node's), stage (none declared reads as `build`), profile, the active packs of
  `source/packs.yaml` and their rules, guards, procedures, MCP servers and gates, its standards, its definition of
  done, its data class floor, folder, machine and agent — each with where it came from. First cut: the node's own
  axes, no merge of its ancestors. Cached in `<BRAIN_HOME>/cache/workspace/` by its inputs' hash; `--json` prints the
  `workspace/v1` document, a new public contract (`schemas/workspace.schema.json`).
- The workspace at session start (`wi-brain-workspace-session-start`): a new `workspace.sh` hook, after
  `inject-rules.sh` on SessionStart and SubagentStart, injects one banner line (the project, its typologies, stage and
  packs) and only the active packs' rule deltas, each pack's within 40 lines, read from the cached workspace; nothing
  outside a registered project or from an engine without `brain.workspace`. `brain lint rules` lists each pack's
  delta, its lines against its budget. No guard switches by the workspace: it only adds or tightens.

### Fixes

- A project's old name resolves wherever a project is typed (`wi-brain-project-ids`, spec-brain-project-ids ID-1):
  `brain <alias> ...` runs that project's plugin and `brain docgraph pin <alias>` pins under its id, each with the
  notice `--project` prints; `$BRAIN_PROJECT` holding an alias keys the timing events by the id, silently (a hook's
  path). A name that is neither an id nor an alias behaves as before.
- The guard's backstop decides before `hooks.json`'s 30 s (`wi-brain-windows-ci-flakes`): `guard.sh` reads the
  locked floor and `guards.owner_strict` (a subshell and `awk` each) beside the Python, 8 s before the backstop, no
  longer after the kill, where those forks took the decision seconds past it on a loaded Windows machine (1.5-5.9 s
  measured), past the 30 s where Claude Code lets the call through unjudged. The decision waits for them until 29 s
  after guard.sh's start at most; not read by then, the floor counts as unknown and every call is refused. The guard's
  soft deadline counts on `time.perf_counter` instead of `time.time`, which moves by 15.6 ms steps on Windows before
  Python 3.13 and with the wall clock (a 2 s deadline was given up after 1.99991 s). `brain test --verdict` says a
  wait for a test slot only for the rounds that found none free, no longer the claim that took one (« 1 s waited for
  a test slot » on a green run with every slot free).

### Changes

- The release preview (`release_check.py --preview`, CI's `release-preview` job) and the release forecast of
  `brain next` and `brain wave check` judge by docs/release.md « After 1.0 » from a tag 1.0.0 on: a registered schema
  that only adds makes the next release a minor, one that narrows or an Upgrade step beyond the standard ones a major
  (the JSON's `kind` `major`, its key `major`, each schema reason's `narrows`). Before 1.0 their output is unchanged
  (`wi-brain-release-preview-after-1-0`).

## 0.8.0 — 2026-12-01 — wave s11: decisions layer v2 (decision premises), contract registry, release policy after 1.0, guards fail closed, branch health and delete-at-merge, guard timing, test semaphore, GP-1 reader leniency

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then `brain release apply` instead. Until then the
   commands this release adds are not there (`brain decision premise` and `premises`, `brain contracts`, `brain
   branches`, `brain health branches`, `brain focus record`, `brain item priority`, `brain perf --categories`, `brain
   test --slots`) and none of its optional keys is read. Do it on every machine and in the brain's CI before a brain
   sets one of them (`config.json` `guards.deadlines` and `guards.deadline_fail`, `branches.idle_days`,
   `branches.delete_on_merge` and `branches.archive`, `usage.guard.test_workers`, `usage.guard.app_working` and
   `usage.guard.app_starts_per_message`; `projects.yaml` `alerts: levels: {branch: ...}`): an engine at 0.7.1 notes
   the `config.json` keys, and its strict check (CI, `BRAIN_STRICT=1`) refuses a file that holds one; it refuses the
   `projects.yaml` level in every mode, an unknown source (« Read by 0.8.0 only », under Changes).
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered. Until then a session keeps
   0.7.1's `guard.sh`: no backstop at 28 s (a guard that outruns `hooks.json`'s 30 s timeout is killed and its call
   goes through unchecked, a commit or a push included), and a `guard.sh` that finds no Python importing brain refuses
   only a commit, a push and a session's Remote Control or permission mode (every call under a locked floor), letting
   an owner's gesture, a program that decrypts and the desktop app's scheduled-tasks tool through (« Changes »).
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`: each local
   checkout of `public.repos` in the registry); by hand, `brain check --public --history` in a checkout they skipped
   (uncommitted work, named in their output) or outside the registry, before its next push.
4. **A machine whose floor is locked: `brain floor lock --apply` again**, in the owner's elevated terminal, once step 1
   installed this engine there (`brain floor status` says whether a lock is in force). A locked floor runs the copy of
   the guard's code and hooks that the lock wrote, the engine it was locked with: until the lock is written again,
   that machine's guard has none of this release's refusals (a guard's internal error, an agent session's
   decryption: « Changes ») and no soft deadline per category. Restart the sessions after it (step 2). A machine with
   no floor lock has nothing to do here.
5. **Upgrade each store's decisions layer to v2**, once step 1 is done on every machine and in the brain's CI: in the
   brain's root, `research_graph --store notes/graph layers upgrade decisions` (the plan: a diff of `schema.yaml`),
   then the same with `--write`, then `brain sync` and `brain check`, merged by a PR of the brain; the same in a
   project's own store (`research_graph` is in the engine's venv, `~/.brain/venv`). `brain init` and `research_graph
   init` now write the decisions layer v2 (the `Assumption` type and its statuses, the `rests_on`, `revisit_when` and
   `affects` edges), but a store keeps the `schema.yaml` it was made with: until it is upgraded, it reads as one with no
   premise, `brain decision premise add` and `brain adr new --rests-on` or `--revisit-when` are refused (naming this
   command), and `brain check` does not warn of the one-way-door ADRs that rest on no premise. The upgrade appends what
   v2 adds, the file's text, comments and the store's own types kept, and loads the store with the result before it
   writes. Not before every machine runs 0.8.0: an engine at 0.7.1 loads the premises as plain edges, one on a node
   pair another edge holds collapses it (its « collapsed edge » advisory), and it runs none of the premises' checks.

Nothing to run for the rest: `config.json`'s schema grew by optional keys only (with a `$defs` entry for the
archive's retention, which the comparison counts as moved), `event.schema.json` by two optional fields of the exec
events (`category`, `steps`), still `v: 1`, and `focus.schema.json` and `queue.schema.json` are new formats. This
release is a minor one because the store's schema moved (step 5) and because it newly refuses what passed, with no key
to turn it off: a guard's internal error refuses what the floor and the owner-only registry protect instead of letting
every call through, an agent session's decryption is refused (`brain vault open`, `drill` and `reseal --apply`
whatever `guards.owner_strict` says, and the programs the registry lists), and a commit, a push or a session's Remote
Control or permission mode is refused once the guard's soft deadline passes, where a harness kill let it through
(« Changes »). Everything else it adds keeps a default or is off until the owner sets it (« Optional », under
Changes).

### Added

- **The branch health indicator** (`wi-brain-branch-health`): `brain health branches` (and `--all`), `brain
  branches [--project P | --all] [--json]` and an alert per repo in `brain alerts` and `brain status` (source
  `branch`, key `branches:<repo>`) name the branches NOT merged into the default branch whose last commit is
  config.json `branches.idle_days` (default 14) days old or more, with their last commit and PR, instead of the raw
  branch total; a branch whose tip is the head its merged PR had counts as merged (a squash leaves no ancestry).
- `brain contracts`: the public-contract registry (`brain.contracts`). Every public contract is declared once with
  its version, read from its one source: each persisted format (the record and file schemas, the store's
  `schema.yaml`, `projects.yaml`'s and `template.yaml`'s keys, the machine-local state files of `brain.migrations`, research_graph's layer catalogue),
  the `--json` outputs a program reads (`brain queue`, `brain doctor`), the commands, positionals and flags of `brain` and `research_graph`, and
  the hook files bash reads. `contracts.lock.json` holds each one's version and the digest of its surface
  (`brain contracts --write`; a test refuses a lock the code no longer matches), and `brain contracts check --against
  REF` (CI's new `contracts` job) refuses a change to a contract with no `Contract: <id> v<N> adr-<id>` line naming the
  version it carries and its ADR, and a version that goes down (`wi-brain-contract-registry`; docs/formats.md, « The
  contract registry »).
- Decision premises (`wi-brain-decision-premises`, docs/premises.md): `brain decision premise add NODE`
  (`--rests-on ID [--kind K] [--holds V] [--since D]`, `--revisit-when ID --when W [--then T]`, `--affects ID
  --effect E [--via V]` from an ADR, `--assume STATEMENT [--slug S] [--class C] [--check v1:...] [--review-by D]`:
  an Assumption node `asm-<project>-<slug>`, made once and shared), `brain decision premise list [NODE] [--json]`,
  `brain decision premise rm NODE ID [--type T]`, `brain decision premises NODE [--json]` (what a node rests on,
  what would reopen it, what it affects, and the reverse; `--json` keys `v` 1) and `brain adr new --rests-on
  ID[=HOLDS] --revisit-when ID=WHEN`, checked before the log is written. Any node that carries a choice may carry
  them; the edges go to `edges/decisions.yaml`, the Assumptions to `nodes/assumptions.yaml`. A write is strict, a
  read tolerant. `brain check` warns of the one-way-door ADRs that rest on no premise, and `brain adr target` names
  each one (`decision.premise-missing`). `brain init` writes the decisions layer v2; a store made before reads as
  one with no premise, and a write says the way (`research_graph layers upgrade decisions`).
- `brain item link` and `brain item unlink`: a premise edge neither takes a node pair's one edge nor is removed by
  `unlink`; removing a layer file's last edge no longer fails (« the edit would change more than the target
  node »).
- `brain focus record`: a focus timer's session outcome (one JSON object with its `event_id`, on stdin or `@FILE`)
  appended once to the owner's focus ledger, `$BRAIN_HOME/ledger/focus/<yyyy-mm>.jsonl`, with `v` and `recorded_at`;
  `session_id`, `task_id`, `external_ref`, `started_at`, `ended_at`, `minutes`, `outcome` and `device` optional and
  typed, any other key kept as given; a replay of the same `event_id` appends nothing (`duplicate`, exit 0), even after
  a call that died between its append and its index; `--json` for the connector; `schemas/focus.schema.json`
  (`wi-brain-focus-record`).
- The guard's soft deadline per category (`wi-brain-guard-soft-deadline`, the owner's option A of 2026-11-29):
  Claude Code kills a guard at its 30 s `hooks.json` timeout and the call goes through unchecked, which 44 commits and
  pushes did in 2026-11. The guard now judges in a worker thread and waits no longer than the call's deadline, counted
  from guard.sh's first line: `config.json guards.deadlines` by category, else shell 17 s, edit 5 s, tool 6 s,
  `shell:commit` and `shell:push` 25 s (within 5-27 s). Out of time, a commit or a push is refused (out of time,
  retry), and so is a session's Remote Control or permission mode; `archive_session` asks the owner's card; every
  other call goes through, as a harness kill lets it, except while the locked floor is on or unreadable, when every
  call is refused (the locked copy's own 18 s timer would refuse it). A refusal the guard found before the deadline
  stands. `guards.deadline_fail` may tighten a category (open, ask,
  closed), never loosen one. The run goes to the guards ledger (guard `deadline`) and its exec event gets the step
  `out-of-time`. guard.sh stops a Python still running at `BRAIN_GUARD_KILL_S` (28 s: its start and imports, which the
  thread cannot bound) and decides the same way, recorded as the category `out-of-time`. `hooks.json` is unchanged.
  `brain perf --categories --propose` bounds its proposal at 27 s, the guard's ceiling. Cost: within the noise for an
  edit or a shell call (~1 ms in process, ~15 ms for guard.sh's process substitution on Windows).
- The guard's time by category (`wi-brain-guard-timing-by-category`): each guard run's exec event names the path its
  call took, `category` (prefilter, cannot-run, edit, read, tool, remote-control, archive, shell, shell:gh, shell:git,
  shell:commit, shell:push; `brain.guards.CATEGORIES`), and the seconds of its parts of 10 ms or more, `steps` (the
  start, the config read, the parse, each check as `guard:check`, the ledger writes, the notes): two optional fields of
  the event schema, still `v: 1`. `brain perf --categories [--kills] [--propose]` (`brain.hooktiming`) shows per hook
  and category n, mean, p50, p95, p99 and max, the slow runs with their largest steps, the timeout kills from the
  transcripts filed under the category of the tool call they held (`brain.guards.category`), and a soft deadline per
  guard category (p99 x 2 within 5-27 s, as `config.json` `guards.deadlines` holds it, which the guard's soft deadline
  above reads). guard.sh's cannot-run event records Python's own exit status.
- `brain item priority --backfill --write` (`wi-brain-priority-proposal`, the owner's answer B): the score's proposal
  written beside each open priority it disagrees with that carries no validation stamp (`priority_proposed`, its
  reason, `priority_proposed_by: backfill`), `props.priority` never changed, an item carrying another module's proposal
  left; a backfill's proposal the score now agrees with is taken away. The lane of `brain queue`, `brain next` and
  `brain item priority` lists them as `P2->P3?`; `--accept` and `--set P` validate them (the stamp says the level
  replaced or kept), after which the item leaves the backfill. `brain sync` does not recompute them.
- Priorities proposed, then validated (`wi-brain-priority-proposal`): `brain item add` without `--priority` proposes
  the new work item's priority at zero token (`brain.ranking.propose`: the value `brain next` ranks by, the wave it is
  placed in, the nearest stated deadline, the owner's words in its idea, its size; a validated priority of an open item
  waiting on it is inherited, a P0 only so) and writes `props.priority_proposed`, `priority_proposed_reason` and
  `priority_proposed_by: score`, never `props.priority`. `brain queue` and `brain next` end with the lane of the
  proposals not validated (`--json`: `proposals`); `brain item priority [ID... (--accept | --set P) | --all --accept |
  --recompute [--write] | --backfill] [--by WHO] [--json]` lists them, validates them by batches
  (`props.priority` and `props.priority_validated`, the proposal kept beside it), recomputes them, and reports what a
  backfill would propose without writing it. `brain sync` recomputes the score's proposals whose signals moved and
  never touches a validated priority; `brain forecast`'s keep rate counts the validation stamp; `brain next`'s rows
  and the plan view (`plan_graph.md`) show a proposed priority as `P2?`.
- `brain queue --json` is a declared contract for a program that reads the owner's queue: each project's document
  carries `v` (1) and each entry its `project`; `schemas/queue.schema.json` names the keys that keep their name, type
  and meaning under that `v` (`id`, `kind`, `title`, `minutes`, `due`, `band`, `score`, `item`, `how`, `held[].p50`,
  `project`), and a reader ignores any other key; fixtures, a contract test and docs/formats.md, « Out: the queue
  document » (`wi-brain-queue-json-contract`).
- **Delete at merge, and an archive before any remote branch deletion** (`wi-brain-repo-auto-delete-branches`):
  config.json `branches.delete_on_merge` (`{owner: bool, owner/name: bool}`) is the code host's
  `delete_branch_on_merge`, planned by `brain branches settings` (`gh api`, read only) and set by `--apply`, the
  owner's gesture (outside a Claude Code session only; in one, the `brain queue add`). `branches.archive` keeps each
  branch the engine deletes from origin (`brain tidy --remote --apply`, `brain branches archive --delete`): a ref
  `refs/archive/<YYYY-MM-DD>/<branch>` on origin in the atomic push that deletes it (the default), a git bundle in a
  store, or none, with a retention per class (`merged` 30 days, `unmerged` 365, `memory` 30, or `"forever"`) and per
  repo; `brain branches archived | prune [--apply] | restore BRANCH` list, prune (the owner's) and restore them.
- A test-worker pool for the machine: the suites running at once take their `-n` workers from one pool
  (config.json `usage.guard.test_workers`, optional, default the logical processors, 0 for no pool) under
  `<BRAIN_HOME>/locks/tests/`. `brain test` waits when the pool is full, or starts with half of what it asked or
  more (its `-n` lowered), and says who holds each slot (session, pid, start); `--slot-wait S` ends the wait (exit
  124), and with `--verdict` the wait counts in the deadline. `brain test --slots [--json]` lists the holders. A
  holder whose pid is gone is reclaimed. `brain gate` and `brain ship` take their workers through `brain test`, and
  `brain ship`'s full suite takes one (`wi-brain-test-semaphore`).

### Fixes

- A shell call the guard judges in Python no longer imports the stale-merge check's modules unless it pushes
  (`wi-brain-guard-timing-by-category`): measured in-process, a plain shell call's `main()` went from 0.42 s to 0.23 s;
  the step `merges:stale` of the new exec events showed it.
- `brain check` and `brain permissions check` in a project brain with no `permissions.yaml` of its own (it falls back
  on the personal brain's) no longer refuse the rules naming the personal brain's projects: the projects a
  `permissions.yaml` names (a project or local rule, `tenants.*.projects`, `sessions.*.project`) are checked against the
  registry beside it, its own brain's, and a name unknown there is still an error
  (`wi-brain-permissions-project-brain`).

### Changes

- **Optional**: nothing to set; each key below is the owner's, by a PR of the brain once Upgrade step 1 is done on
  every machine and in its CI (« Read by 0.8.0 only », below).
  - Off until the owner sets it:
    - `config.json` `branches.delete_on_merge` (none named by default): the code host's `delete_branch_on_merge`, per
      owner (`{owner: bool}`, every registry repo of that owner) or per repo (`{owner/name: bool}`), planned by `brain
      branches settings` (`gh api`, read only) and set by its `--apply`, the owner's gesture, outside a Claude Code
      session only (`wi-brain-repo-auto-delete-branches`, « Added »).
    - `config.json` `guards.deadline_fail` (none by default): what a guard category does once its soft deadline
      passes, `open`, `ask` or `closed`, tightening the engine's, never loosening it: a commit or a push always fails
      closed (`wi-brain-guard-soft-deadline`, « Added »).
    - `projects.yaml` `alerts: levels: {branch: ...}`: the level of a project's branch health alert (source `branch`),
      a warning without it (`wi-brain-branch-health`, « Added »).
  - On by default, a key to tune it:
    - `config.json` `guards.deadlines`: the guard's soft deadline per category, in seconds (5 to 27); without it the
      guard applies its defaults (shell 17 s, edit 5 s, tool 6 s, `shell:commit` and `shell:push` 25 s). After a week
      of 0.8.0 events, `brain perf --categories --propose` prints values from the history
      (`wi-brain-guard-soft-deadline`).
    - `config.json` `branches.idle_days` (14): the age from which an unmerged branch is named by the health indicator;
      `branches.archive` (mode `ref`; retention `merged` 30 days, `unmerged` 365, `memory` 30, or `"forever"`; per
      repo under `repos`): what is kept before the engine deletes a remote branch, `bundle` or `none` for a remote that
      refuses refs outside `refs/heads` (`wi-brain-repo-auto-delete-branches`).
    - `config.json` `usage.guard.test_workers` (the logical processors; 0: no pool): the machine's test-worker pool
      (`wi-brain-test-semaphore`); `usage.guard.app_working` (5) and `usage.guard.app_starts_per_message` (10): the
      desktop app's caps that `brain wave plan` sizes a round by (`wi-brain-wave-plan-app-caps`).
- **Read by 0.8.0 only**: an engine at 0.7.1 notes `config.json` `guards.deadlines` and `guards.deadline_fail`, the
  `branches` keys `idle_days`, `delete_on_merge` and `archive`, and the three `usage.guard` keys above in read mode,
  keeping its defaults, and its strict check (CI, `BRAIN_STRICT=1`) refuses a file that holds one; it refuses
  `projects.yaml` `alerts: levels: {branch: ...}` in every mode (an unknown source). A brain sets one once every
  machine and its CI run 0.8.0.
- `brain audit`'s `features.md` check (ruleset 14) compares a repo whose FEATURES.md is rendered from another repo's
  store with its coverage figures masked, and reports a file behind its Feature rows P2 (it lags: a release renders
  it again) instead of P0; the store's own repo, which `brain sync` renders, is still compared exactly, and a file
  that is not generated or is a render of a kind the check does not accept stays P0 (`wi-brain-engine-debt`, batch 6).
- The inventory's complexity hotspots are split into steps, every new one at complexity 15 or under: `collect` (67
  -> 9: the modules, the scripts, the declared commands and package.json bins, the modules' own commands), `layout`
  (30 -> 13: pyproject.toml read, then setuptools' package-dir and packages), `tests_reach` (26 -> 7), `run_mentions`
  (26 -> 10), `code_stores` (26 -> 13), `edges` (25 -> 7: the `-m` lines, the file names, the command names),
  `module_index` (23 -> 8), `module_evidence` (18 -> 7: the direct vias, then the reach) and `evidence` (16 -> 4);
  no function of the inventory is above 15 any more, and `brain audit --all --json` is byte-identical before and
  after (`wi-brain-engine-debt`, batch 6).
- Readers tolerate what a later minor may add to a typology pack (`wi-brain-gp1-reader-leniency`, GP-1,
  docs/typologies.md « Readers tolerate, writers refuse »): a stage gate given as a mapping (`{id, text, check}`) is
  a note in read mode, read as its text, and a clause of done whose `evidence` this engine does not know is a note
  that `brain item clauses` lists; both stay errors in strict mode (CI) and in the engine's own files. The writers
  refuse them whatever the mode: `brain item close` refuses a done item that takes such a clause (`brain update`),
  and `brain typologies propose --apply` writes into no pack that holds one.
- A guard's internal error no longer lets every call through (threat T29): it refuses what the floor and the
  owner-only registry protect, a git commit, a git push, a gesture of `brain.gestures`' registry, a shell call the
  guard cannot read, a session's security settings and the desktop app's scheduled-tasks tool (`brain.guards.protected`),
  the reason naming the guard that failed; any other call goes through, logged in `ledger/errors.log` and in the
  guards ledger (check `error`). A check's error is lifted by its guard's override (`BRAIN_GUARD_ALLOW=secrets:error`).
  The soft deadline, `guard.sh`'s backstop and `guard.sh` without a Python that imports brain refuse the same calls
  (an owner's gesture and the scheduled-tasks tool are now refused out of time too), and a refusal whose ledger write
  fails stays a refusal (`wi-brain-guard-error-fail-closed`).
- No agent session decrypts (threat T05): `brain vault open`, `drill` and `reseal --apply` are refused by the guard
  whatever `guards.owner_strict` says, and `brain vault reseal --apply` refuses itself in an agent's session (exit 2)
  as `open` and `drill` do; the owner-only registry lists the other programs that decrypt or print a stored secret,
  refused the same way: `age`/`rage -d`, `gpg -d` (any spelling of `--decrypt`), `sops -d`, `decrypt`, `exec-env`
  and `exec-file`, `secret-tool lookup` and `search`, `security find-*-password -w|-g`, `Get-Secret` and
  `Get-StoredCredential` (a new automation catalogue id, `decrypt`, floor `keys`) (`wi-brain-no-agent-decrypt-test`).
- **`brain check` no longer scans the worktrees for its hygiene line** (`wi-brain-check-hygiene-cache`): the « N
  stale worktree(s), M merged branch(es) » line is read from the last measure, cached with its age in
  `<BRAIN_HOME>/cache/hygiene/<project>.json` (derived, local: losing it costs one measure) by `brain tidy` (its plan,
  or what an `--apply` left), `brain refresh`'s tidy, the alerts pass (`brain alerts --notify`: one project per pass,
  never measured first, then the oldest line 6 h old or more, within the pass's time limit) and `brain check
  --hygiene`, which measures it now. The record names the main checkout it was measured for (two brains sharing a
  `BRAIN_HOME` keep their own); an `--apply` that failed or kept a step forgets it. A line older than a day says it is stale; none measured
  says so (`brain check --hygiene` or `brain tidy`). That scan was 370 git calls over ~99 worktrees, about 40 % of a
  check: on the owner's brain a quiet check went from 106 s and 504 git calls to 42 s and 78.
- `denylist._own_root` keeps each folder's `git rev-parse --show-toplevel` for the process, as
  `paths.main_checkout` does (`wi-brain-git-toplevel-memo`): 50 git calls of a check become 5.
- `brain resources` and the cockpit's band read the process tree from one parent map (psutil's `_ppid_map`, with
  `process_iter`'s ppid as the fallback) instead of asking each process its parent (`wi-brain-resources-ppid-snapshot`):
  `brain resources` 16-18 s to 9.6 s, `--quick --json` 10-11 s to 3.6 s on 545 processes.
- The version policy after 1.0 (ROAD-5, docs/release.md « After 1.0 »): from a tag 1.0.0 on, an additive change is a
  minor and a change that breaks a brain a major. `release_check.py` refuses a patch whose registered schemas changed
  at all (an optional key, a node type, a new format) and a patch or a minor with a schema that narrows (told by
  brain.schemadiff, `brain schema diff`'s comparison; a template `brain init` writes once by its lines; what cannot
  be compared errs towards a major) or an Upgrade step beyond the standard ones. Before 1.0 nothing changes; CI's
  `release-check` job installs PyYAML (`wi-brain-release-policy-after-1-0`).
- `brain tidy --remote --apply` reads each merged remote branch again before deleting it (one whose tip the default
  branch no longer holds is kept) and archives it first, in the same atomic push, its tip leased: a ref
  `refs/archive/<date>/<branch>` on origin unless config.json `branches.archive.mode` says `bundle` or `none`; its
  plan says what the archive step keeps (`wi-brain-repo-auto-delete-branches`). A remote that refuses refs outside
  `refs/heads` needs `mode: bundle` or `none`; a machine still on 0.7.1 deletes without the archive; the archives
  stay until the owner's `brain branches prune --apply`. Declare `alerts: levels: {branch: ...}` in projects.yaml only
  once every machine and CI run 0.8.0: an older engine refuses the unknown source.
- `brain wave plan` sizes a round by the smaller of the desktop app's working sessions (config.json
  `usage.guard.app_working`, optional, 5) and the guard's sessions cap, less the coordinator; by the machine's
  test-worker pool over the workers a lot uses (`--workers N`, 4; `--at-once N` still names the PRs verified at once
  instead); and by the sessions one owner message starts (`usage.guard.app_starts_per_message`, optional, 10). It
  names the cap that binds and each lot that waits, with why (« Lots that wait »; `waits` in `--json`); `brain next`
  marks the first round's lots that wait. On a 16-processor machine with the defaults a round holds 4 lots, where it
  held 3 (`wi-brain-wave-plan-app-caps`).

## 0.7.1 — 2026-11-28 — hook timeouts and the merge gate per repo

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then `brain release apply` instead. Until then the
   commands this release adds are not there (`brain wave placements`, `brain wave propose`), and config.json's
   `merge.repos` is not read: an engine at 0.7.0 notes it, and its strict check (CI, `BRAIN_STRICT=1`) refuses a file
   that holds it, so set it only once every machine and the brain's CI run this release.
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered. Until then a session keeps
   0.7.0's `hooks.json` and `inject-rules.sh`: the hooks' old timeouts (10 s for the rules, 5 s for the hints), which a
   loaded machine overruns, so Claude Code kills the hook and the action passes unchecked or the session starts
   without the owner's rules (« Fixes »); and the guard does not read the automation levels of `session-archive` and
   `handover-remote-control` (« Changes »). A machine whose floor is locked runs the managed copy of the hooks that
   `brain floor lock --apply` wrote: the new timeouts reach it only once that command is run again there, in the
   owner's elevated terminal (`brain floor status` says whether a lock is in force).
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`: each local
   checkout of `public.repos` in the registry); by hand, `brain check --public --history` in a checkout they skipped
   (uncommitted work, named in their output) or outside the registry, before its next push.

Nothing to run for the rest: no registered schema moved (`config.json`'s grew by the optional `merge.repos` only).
The guard's archive case now follows `session-archive`'s level, whose engine default `ask` shows the approval card
inside the case's conditions where 0.7.0 let the archive through: a brain that wants 0.7.0's behaviour sets
`automation.levels.session-archive` (and `handover-remote-control`) to `auto` in `config.json` (docs/automation.md).
A script that stamped a review with `--pr` before pushing now stamps without `--pr`, pushes, then stamps with `--pr`
(« Changes »).

### Added

- Every node's organ (`wi-brain-organ-placement`, `brain.organ_placement`): the module of the registry a node serves,
  its own `props.module`, else derived from the modules of its neighbours placed by hand, one hop along `documented_in`,
  `implemented_by`, `tested_by`, `specified_by`, `decided_by`, `enforced_by`, `delivers`, `learned_from`, `led_to`
  and `part_of` (a clear majority: the first module has twice the votes of the second), with its votes per module and
  edge type and a weight per module. The module view (`notes/modules_graph.md`) gains a placement section: per node
  type, the nodes placed by hand, derived, split and unplaced, and the hand placements the links contradict (another
  module's clear majority of two votes or more);
  `brain modules --json` gains `placement`; `brain item show` and `brain features show` print the node's organ line
  (`--json`: `organ`). Computed when read: no file or format changes. A brain's module view changes on its first
  `brain sync` under this engine.
- `brain wave placements [ID]... [--all] [--json]`: where each open item may go among the waves, at zero token
  (`brain.placement`, `docs/placements.md`). An item's new `props.place` (format v1: `;` clauses such as `wave s11`,
  `wave s11 or s12`, `earliest`, `latest`, `before 1.0`, `after 1.0`, `after wi-a`, `with wi-b`, `own-lot`, `round N`,
  `proposed`, `unplaced`, `out owner|later|trigger`) is authoritative; else the placement words of its free text
  (`props.wave_planned`, `planned_wave`, `wave_fit`, `wave`, `after_1_0`, the `decided_*` answers, `track`) are read,
  never guessed. Each item is resolved to wave places and a status (composed, pinned, choice, constrained, free, out,
  unparsed, none), with its `props.place` form; the questions it leaves (a choice, two waves in one text, sources that
  disagree, bounds that contradict, a wave reached or dropped, a wave or an item named that is not there) are listed.
  Its `--json` keys are a public contract (`format` 1, keys only added). `brain check` warns on a malformed
  `props.place` (`wi-brain-placement-grammar`).
- `brain wave propose [--waves N] [--from WAVE] [--items N] [--points N] [--at-once N] [--no-merged] [--against FILE]
  [--all] [--json]`: the wave composer, at zero token (`brain.propose`, `docs/propose.md`). It drafts the N waves after
  the last pending one from the open items' rank, `depends_on`, placements (`brain wave placements`: a pin, a choice,
  earliest, latest, `after` an item, `with` one, `own-lot`), sizes in points and a capacity (given, else what the last
  reached waves closed), the items merged but not closed counted done; each wave's items, standing batches, lots and
  rounds (`brain wave plan`'s cutter, six sessions at most), doors and release (a pending wave already composed keeps
  the plan's; a standing item composed there stays its batch), what waits on the owner, a pin's or a choice's
  prerequisites placed before it (due by the wave before, ahead of the overdue items); then the eras' due items, a
  `with` pair split and a choice missed asked, the items left out with their reason, the questions, the checks and the
  risks; `--against` an earlier
  `--json` says what moved. Its `--json` keys are a public contract (`format` 1, keys only added). It writes nothing
  (`wi-brain-wave-propose`).

### Fixes

- Hooks killed at their timeout under load (`wi-brain-hook-timeout-trace`; 308 kills in one machine's transcripts,
  `inject-rules` among them on 2026-11-27, which starts a session without the owner's rules):
  `inject-rules.sh` starts no process any more (each `tr`, `sed`, `awk`, `dirname` or `$(...)` cost 35 to 90 ms on
  Windows at rest, seconds under load: 1.05 s at rest before, 0.21 s after); the engine's exec events go to one file a
  day (`ledger/engine/exec-[bash-]<yyyy-mm-dd>.jsonl`; the months' files before are still read and pruned), since on
  Windows an append to a file of 5 MB or more cost every hook ~0.3 s; the timeouts are sized for a loaded machine
  (30 s for every guard and for the rules, 15 to 20 s for the hints and the start notices, 10 s for `midsession`);
  `brain alerts` raises a hook Claude Code killed at its timeout in the last 24 hours, read from the transcripts'
  `hook_cancelled` entries (`hook-timeout:<script>[-<argument>]`, error for a guard and `inject-rules`); and the
  budget watch tells a session at its first tool call when its start left no mark of the rules injection.

### Changes

- The automation levels enforced (`wi-brain-automation-guard`, spec-brain-automation-levels S3; docs/automation.md
  « Enforcement »): the guard hook reads `session-archive`'s level on `archive_session` (and on the
  `set_remote_control` off before an archive) and `handover-remote-control`'s on a hand-over's Remote Control, inside
  their conditions: `manual` refused (an archive outside them too, and when the ledger cannot log the refusal), `ask`
  (the engine's default) the guard's own `permissionDecision: ask`, the card, logged `asked`, whatever the tool's
  native rule (the other gesture's allow on `set_remote_control`, or a level lowered since the last render: a lowering
  holds at once; an owner's allow rule no longer lifts the card, their level `auto` does), `auto` allowed with no card
  (`permissionDecision: allow`). `ask` reads `manual` in a permission mode
  where an ask shows no card (`bypassPermissions`, `dontAsk`, an unknown mode or none given: refused). The guards
  ledger's rows carry the `level` they read. `brain permissions render --level user` (and `install.ps1 -Apply`) writes
  each of the two tools at the highest level of its gestures as a native rule (auto allow, ask ask, manual deny; an
  allow no guard sees withheld) and takes the tool's other verdicts out, so that an owner's allow rule for
  `archive_session` becomes the ask rule of the default level at the next install; `--json` adds `automation`. In an
  agent's session `brain refresh` and `brain release apply` fast-forward the engine clone at `engine-clone-pull`'s
  `auto` only, and say `not pulled` with the command below it. `brain automation explain` prints each gesture's
  `enforced:` line.
- The merge gate per repo, from config.json's new `merge.repos.<owner/name>` (docs/merge-driver.md): `ci: false`
  declares a repo without CI, whose head reporting no check no longer refuses its PR in `brain ship`: the merger's own
  local checks (the views regenerated or the store checked, the targeted tests) stand for the CI, the gate's stamp
  records it, and no CI is awaited after a catch-up; `brain merge-ready` alone still blocks it, marked `local`
  (`wi-brain-gate-local-checks-no-ci`). `review_exempt: [globs]` lists the files that are no code (records, docs,
  views): a PR every file of which one covers needs no review stamp in `brain merge-ready`, `brain ship` and `brain
  gate`, and one file outside makes it a code PR (`wi-brain-gate-review-scope`). A repo the section does not name
  keeps today's rules.
- The merge gate's body check of a private repo's PR refuses a secret only: its title and body may name its owner,
  projects and hosts; a public repo's are checked as before (`wi-brain-gate-body-terms-public-only`).
- `brain review stamp HEAD --note FILE` without `--findings`/`--fixed` takes its counts from the note's finding
  lines: findings (a refuted line recorded as `refuted`, never open), fixed, contested; a note with no finding line is
  refused. A stamp is refused while the worktree holds a change HEAD lacks, and with `--pr` (a GitHub remote) unless
  the head is the PR's pushed head. `brain review rounds` counts the same note stamped on the PR's next head as a
  re-stamp of its round, not a new round (`wi-brain-review-stamp-from-note`).
- A script or session that stamped with `--pr` before its push now pushes first: stamp HEAD without `--pr` for
  `brain gate`, push, then stamp it again with `--pr` (docs/review.md, « 3. The stamp »); keep the note outside the
  checkout, where an untracked file counts as a change HEAD lacks.
- `brain wave plan` and `brain next` count an item whose PR merged but is not closed yet as done, with
  `brain wave close-merged`'s mapping over the project's repos (git only): out of the lots, the rounds and the quick-win
  slot, a satisfied prerequisite, listed apart in the plan's head (« Merged, to close (N) ») with the
  `close-merged --write` that closes them; a repo that cannot be read is said and leaves its items open, as does a
  repo with no changelog fragment folder (a planning repo's titles name the items they file). A merged item that still
  holds work (a standing debt item, `props.left`, `props.external_blocker`) stays open, listed « merged, work left,
  kept open » (another wave's, « kept open outside the wave »); while one is kept, the advice is to close the others by
  hand, as `close-merged --write` would close the kept ones too.
  `brain wave plan --include-merged` keeps them in the lots, said merged; `--no-merged` reads no PR (the plan as before).
- `brain wave close-merged` reads the merged PRs in one `git log` instead of one `git diff` a PR (a range of hundreds of
  PRs took tens of seconds); same mapping.
- `brain wave plan` cuts lots by weighted surfaces: an item's strong entries (what its title, `props.where`,
  `props.size_reason` or `props.files` name, a `brain.x` module read as `brain/x.py`, a narrow feature's CodeRefs) join
  a lot; weak ones (a spec document, a context prop, a broad feature's or its module's CodeRefs) meeting each other are
  listed as « Possible conflicts » and join nothing, so a spec document every item cites no longer folds a wave into
  one lot. The files the repos' last 100 first-parent commits mostly add to count hot (« Hot by history »); a lot over
  8 items or with a `depends_on` chain over 3 is split at its most shared file (« Lots split », a merge-order note); a
  broad item (more than 30 strong entries, or a standing debt item: `props.audit_repo` or `props.standing`) is a lot of
  its own, last when nothing waits on it. The JSON gains `possible`, `cuts` and `history`; a lot, `broad`.
  `brain next`'s lots leave the history aside (one `git log --numstat` a repo on every call).

## 0.7.0 — 2026-11-25 — wave s9: automation config and catalogue, answers lane fixes, hand-over without prompt, render user MCP, xerj backend, hardware-cad pack, standards score

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then `brain release apply` instead (0.6.1's gesture, which
   runs the installer's `-Apply`: it updates the core plugin before it renders the permissions, so one run brings the
   guard's new matcher and the allow rules it bounds). Until then the commands this release adds are not there
   (`brain automation list` and `explain`, `brain adr revisit`, `brain graphs`, `brain milestone path`, `brain
   standards score`, `brain modules --personas`, `brain forecast --critical`, `brain index --backend xerj` with
   `--serve` and `--stop`, `brain render --target cursor --home`, `brain tui --once --zoom`) and none of its optional
   keys is read. Do it on every machine and in the brain's CI before a brain sets one of them (`config.json`
   `automation` and `overlap`, `projects.yaml` `standards.coverage`): an engine at 0.6.1 notes them, and its strict
   check (CI, `BRAIN_STRICT=1`) refuses a file that holds one (« Read by 0.7.0 only », under Changes).
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered. Until then a session keeps
   0.6.1's `hooks.json` and `guard.sh`: the desktop app's `archive_session` never reaches the guard (an allow rule for
   it lets every call through, the archive case's conditions unchecked), the guard's tool matcher is stopped after
   10 s instead of 30, and a `guard.sh` that finds no Python importing brain lets `set_remote_control` and
   `set_session_permission_mode` through to the app's card instead of refusing them. The archive case holds only in a
   restarted session, on a machine whose core plugin, as Claude Code installed it, carries this release's matcher.
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one until then. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`:
   each local checkout of `public.repos` in the registry); by hand, run `brain check --public --history` in each
   public repo's checkout they skipped (uncommitted work, named in their output) or outside the registry, before its
   next push.
4. **A machine whose floor is locked: `brain floor lock --apply` again**, in the owner's elevated terminal, once step 1
   installed this engine there (`brain floor status` says whether the managed hooks are in force). A locked floor runs
   the managed copy of the hooks that `brain floor lock --apply` wrote, and its `allowManagedHooksOnly` keeps the
   plugin's own hooks from running: the copy an older engine wrote has no `archive_session` in its matcher. Until it
   is run again, that machine's guard never sees `archive_session`, so an allow rule that lets `archive_session` or
   `set_remote_control` through is withheld there (`brain.permissions.GUARD_REQUIRED`): `brain permissions render`
   lists it as expired and the installer's `-Apply` takes it out of the settings (its line `withheld`), `brain
   permissions check` fails on it, `brain check` and `brain doctor` warn of it, and the app's approval card asks at
   each archive. Restart the sessions after it (step 2). A machine with no floor lock has nothing to do here.
5. **An allow rule for `archive_session` at a project's or a tenant's level: move it to a user level.** An allow rule
   that lets `archive_session` through (the tool, its server `mcp__ccd_session_mgmt__*` or a wildcard that matches
   it) now waits for the guard of each machine, which only a level the installer renders per machine can follow: such
   a rule is refused outside the user levels (`engine`, `global`, `profile`, `machine` in `permissions.yaml`), since a
   project's or a tenant's settings are committed and read by every machine. Until it is moved, `brain permissions
   check` fails on it, and so does `brain check` in the brain's root. The exact rule
   `mcp__ccd_session_mgmt__set_remote_control` is no longer never grantable and is held at the user levels only too.
   A brain whose `brain permissions check` says OK under this engine has nothing to do here.

Nothing to run for the rest: no registered schema moved (`config.json`'s grew by optional keys only; `personas.yaml`
is a new format). This release is a minor one because it newly refuses or asks what passed, with no key to turn it
off: the guard's archive case (`archive_session` outside a finished child or a hand-over's predecessor asks the
owner's card, which no allow rule lifts), the allow rules a guard bounds withheld where the guard does not see their
tool (steps 4 and 5), `guard.sh` with no Python refusing a session's Remote Control and permission mode, and the
guards refusing a session's write into the desktop app's session files, their index's cache or a transcript
(« Changes »). Everything else it adds is off until the owner turns it on (« Optional, off by default », under
Changes). One check acts by itself, a warning only: `brain check` in a brain's own root warns of a rule, a procedure
step or a memory note that restates another (`overlap.warn`, default 20 %).

### Added

- The engine ships a third typology pack, `hardware-cad` (a physical or cyber-physical product): the software catalog
  under the `hardware-cad` profile, three clauses of done (`physical-evidence`: a hardware or simulated run recorded
  with its run id, date and data hash; `failsafe-tested`: an emergency stop and a lost link put the device in its safe
  state; `design-checked`: schematics, bill of materials and netlist in step, the electrical and design rule checks
  passed), two one-way doors (`hardware-spec`, `safety-interlock`) and two roles. An item of typology `hardware-cad`
  (or its sub-profiles `hardware` and `engineering-product`) takes its clauses from this release on; a brain takes the
  pack's other parts with `from: engine` in its `packs.yaml` (`brain typologies propose`).
- `brain adr revisit [--all] [--today D] [--json]`: the ADRs in force whose « Revisit if » is already met or lapsed,
  read from their prose at zero token (`docs/revisit.md`): a node they name now done, reached, have, retired,
  answered, integrated or archived (dropped: lapsed), a wave closed, a day or a span (« after a month ») reached, a key
  of `config.json` whose value differs from the ADR's day (git's first-parent history); each with its evidence. A
  flagged ADR that a later ADR names by its id, dated on or after its newest trigger, is reviewed and left out
  (`--all` shows it). No change to the decision log. Its `--json` keys are a public contract (`v` 1, keys
  only added): `v, today, logs, adrs, with_revisit, flagged, reviewed, counts`. `brain resume` gains a section with
  the first flagged ADRs, and `brain digest` one with the triggers met in its window (`--json`: the new key
  `revisit`) (`wi-brain-adr-revisit-report`).
- `brain automation list [--json]`: the automation catalogue (`brain.gestures.CATALOGUE`, docs/automation.md), every
  recurring owner gesture, the ones a session runs too (the engine clone's pull, a session's archive, Remote Control
  at a hand-over, the merge go, a workflow's launch) and every owner-only command: its stable id (the key
  `config.json`'s coming `automation` section will set a level by), its level today and its source, its ceiling
  (manual, ask or auto: the highest level the engine allows), where it runs (a session, the owner's terminal, their
  elevated terminal, the harness), its conditions and its floor category (AUTO-1: the never-grantable categories, the
  elevated terminal, the rules' text and raising a level, locked at manual). `brain.gestures.effective` reads a level
  above its ceiling, unknown or unreadable, and any level of a floor gesture, as manual. Read only, zero token; no
  guard reads the catalogue yet (`wi-brain-automation-catalogue`).
- config.json's `automation` section, version 1 (`{"v": 1, "levels": {gesture id: manual, ask or auto}}`;
  `brain.automation`, docs/automation.md): a gesture's level is the engine's default (today's behaviour: a new engine
  never raises one), then the section, then `<BRAIN_HOME>/automation.json`, a machine file of the same shape that may
  only lower a level. A config.json that `$BRAIN_CONFIG` names never raises a level above the one found without it
  (the engine's default when none is found). Fail closed: a level above its ceiling, unknown or unreadable, any floor
  gesture's, and a section or file this engine cannot read, read `manual`; an id the catalogue does not hold is
  ignored with a note. `brain automation explain [GESTURE] [--json]` says, layer by layer, where each level comes
  from, and `brain automation list` shows each level's source. `brain config --check` and `brain check` refuse a
  floor gesture set above `manual`; an unknown id, an unknown level or one above its ceiling is a note (an error in
  strict mode, CI). No guard reads a level yet (`wi-brain-automation-config`).
- xerj, an opt-in backend of the code index, never chosen by default (GitNexus stays the search authority, CBM-1): `brain
  index --backend xerj` reads each declared repo's branch head with `git archive` into
  `$BRAIN_HOME/code-index/xerj/snapshots` and runs `xerj autoindex --no-graph` on it under the repo's prefix (two
  repos sharing one are refused), read from its `xerj-done` line (exit 0 and 3 finished, 4 a decision reported, never
  answered; no line a failure), recorded in `$BRAIN_HOME/code-index/xerj/record.json`; `brain health code-index` says
  its line once it indexed a repo, never counted, and an installed xerj never lifts the declaration error of repos
  with no counted backend; `brain.codebackends.search(query, repo, k, backend="xerj")` returns ranked rows (rank,
  path, line, name, kind, score) from `xerj search --json`. Its node is a stack whose start and stop are the new
  `brain index --backend xerj --serve` and `--stop`: detached on 127.0.0.1:9200, TLS and keys off, lexical, its data
  under BRAIN_HOME; a port held by another service is left alone; the stop signals only the process of the engine's
  binary that its lock names (SIGTERM then SIGKILL; forced at once on Windows, where a detached node has no console).
  Every call runs with `XERJ_DISABLE_FEEDBACK=true`, `XERJ_NO_AUTOSTART=1` and `HF_HUB_OFFLINE=1`; never `xerj init`.
  The binary is built by the owner from xerj's public main (`docs/code-index.md` « xerj »; tier `code-index-xerj`)
  (`wi-brain-code-index-xerj-backend`).
- The guard's archive case (`brain.guards.archive`, `wi-brain-coordinator-handover-no-prompt`): the desktop app's
  `mcp__ccd_session_mgmt__archive_session` now goes through `guard.sh tool` (hooks.json's matcher). It passes, logged
  `allowed` with its case, only for a finished session the caller started (`child`, not a coordinator) or for the
  caller's predecessor at a hand-over (`predecessor`: a coordinator by name or a chain root whose live, detached
  coordinator successor the caller is, its hand-over note written), with none of the target's children blocking,
  every PR of its app file merged or closed and each of its folders (`cwd`, `worktreePath`) gone or the top of a
  checkout with no change and nothing ignored but caches (the archive removes its worktree). Any other call, an
  unlogged pass and an error get `permissionDecision: ask`: the owner's card, which no allow rule lifts. So an owner's
  allow rule for `archive_session` lifts the card only inside those conditions (`docs/guards.md`, « The archive
  case »). `brain.sessions.app_work` reads a session's PR states and folders from its own app file.
- `brain.permissions.GUARD_BOUNDED`: the exact allow rule `mcp__ccd_session_mgmt__set_remote_control` no longer falls
  in `security-settings` (`check`, `grant`, `render`, `explain`); `brain.guards.remote_control` refuses every call
  outside its three cases. Any other rule naming Remote Control stays never grantable.
- `brain forecast` keeps what its scheduler knows (model 3, additive keys of format 1): each item's `start`
  (p10-p90), its drawn `hours` and its `critical` index per group it belongs to (the share of futures in which it
  lies on the chain that sets the group's finish, Van Slyke 1963), each milestone's and the backlog's most frequent
  `chain` (what each link waited on, the most frequent of the chain's futures: a gate, a dependency or a lane another
  item freed; a gate counted from an item's end, a Go/NoGo's lag or a calendar from an item, keeps the chain going
  through that item, a milestone's own calendar from an item too), and `past`, the ledger's first
  session and done day of the done and doing members of the open milestones. `brain forecast --critical
  [<milestone>]` prints the chains, capacity- or dependency-bound, and one milestone's items with their index, start
  and end (`wi-brain-forecast-starts-critical`).
- `brain graphs [--project P | --all] [--json]`: every graph of a project, or of every project, in one list, at zero
  token and writing nothing (`docs/graphs.md`): each store's layers (the store's own `layers:` then the catalogue's;
  the recorded and the catalogue's version; written, generated or mixed; node and edge counts by type; the last
  commit of their files and whether one has uncommitted changes; query and impact entries; what reads them) and the
  catalogue's layers it lacks with the command that adds them; its overlays; its code index per backend against the
  branch head, from the records and git alone; its `docgraph/` documents (a read project's pinned copy under that
  project with `--all`); the source files beside the graph. Its `--json` keys are a public contract (`v` 1, keys
  only added): `v, scope, projects` (`wi-brain-graph-registry`).
- `brain milestone path [--check] [--json] [--history] [--width N]` and the Milestones tab's Path view (`v`, after
  Trajectories; `brain tui --once --tab milestones --view path`): the order of the milestones (UX-12). An arc A → B is
  derived when an item of B still waits on an item of A (both open; `--history` counts the done pairs too), weighted
  by its pairs of items; a declared `depends_on` between two milestones wins over a derived arc the other way. The
  ranks run left to right with the milestones of a rank in parallel, each with its items done out of its live items
  and its p50; a mutual wait is a knot `⟦a ⇄ b⟧`, and `--check` lists each one with its pairs each way and how to
  settle it (exit 1 while one is left); `◆` marks the longest chain of p50 work. Under 120 columns the path is a tree.
  `cockpit.milestone_layers` gives the data to the view, the command and the later PERT and HTML views; `--json` is a
  public contract (`v` 1) (`wi-brain-milestone-order`).
- `brain render --target cursor --home` plans the user-level `~/.cursor/mcp.json` for the machine-wide MCP servers
  (those of the packs without `projects`, such as the Brain's own server) with each entry it adds or changes, and
  `--home --write` merges it: its `mcpServers` entries only, every other server and key kept with the file's format,
  written atomically, a file it cannot read refused and never overwritten, a second run a no-op; `--home --check`
  exits 1 while it is not current. `--write` alone still never writes the home folder, and the plan of `brain render
  --target cursor` names the home file; the `--json` rows gain `entries` and the answer `home`. The setup wizard's
  Cursor step shows this command (`wi-brain-render-user-mcp`).
- `brain check`, in a brain's own root, warns when one of the brain's texts restates another: a rule, a procedure
  step or a memory note (a `## ` section, or a file without one) whose entity-neutral 8-word shingles (ids, dates,
  numbers and the brain's entity names dropped) are at least `overlap.warn` percent of the smaller unit's
  (`brain.overlap`, `docs/overlap.md`; the method of agency-agents' originality check, MIT, rewritten in Python). A
  warning, never an error. New `config.json` keys, all optional: `overlap.roots` (default the neutral source's rules
  and procedures and the memory notes), `overlap.exclude` (default `**/MEMORY.md`), `overlap.warn` (default 20) and
  `overlap.min_shingles` (default 10); an older engine notes and keeps them. `brain review prep` adds the pairs a PR's
  touched files take part in to the packet's notes when the procedure lens is called (`wi-brain-rule-overlap`).
- Presets and personas beside a module registry (`brain.presets`, `wi-brain-sigma-personas`): a store that keeps
  `modules.yaml` may keep `personas.yaml` (a new format, `v: 1`, `schemas/personas.schema.json`), its presets, each a
  set of bricks, modules and distributions, with optional ones and whether it uses AI. `brain modules --check`
  validates the file (exit 1; `brain check` warns), and the new `brain modules --personas [--json]` runs two checks
  on each preset: its set closed under the map's hard dependencies (`open`, or `incomplete` while a module's
  dependencies are unclassified, never a silent pass), and a preset without AI pulling no AI module nor a
  distribution that ships one (`violated`; the map's `ships_in` says which distributions ship which modules). Exit 1
  when a preset is open or violated (run from a store that reads another's registry, `config.json` `modules.store`,
  it checks the file beside that registry; it runs alone, refused with `--check` or `--diff`); `brain modules
  --check` and `brain check` warn of each fault
  (docs/modules.md, « Presets and personas »).
- `brain standards score [--json]`: a project's scorecard on its standards. Each applicable row scores from the new
  `projects.yaml` `standards.coverage` key (`{id: status}` or `{id: {status, by}}`, the statuses of a row's own
  coverage): 2 for have, 1 for partial, 0 for none or not said (listed, so the score is a floor), a row of n/a left
  out; the points by catalog and domain, the total, its percent and its band (prototype, production from 18 of 34,
  hardened from 28 of 34). `brain standards check` and `brain check --all` check the key (a mapping, known statuses,
  known ids). The software catalog gains five rows from a grid of resilience pillars (95 rows): `sw-debt-tracked`,
  `sw-hot-paths`, `sw-sobriety`, `sw-alert-runbooks` and `sw-onboarding-time` (`wi-brain-standards-score`).
- The cockpit's Trajectories have an item level (`brain tui`, Milestones, Trajectories: `z` or Enter on a milestone's,
  an era's or a wave's row): its items as Gantt lanes, a wave's by lot and the others in the scheduler's order, each
  with its past bar from its first session to its done day, its start-to-finish band, its est. h (a done item: its
  actual hours) and its `crit.`, the share of futures in which it lies on the chain that sets the row's finish; `c`
  marks that chain with `◆` and says it in the heading, Enter opens an item's detail (on the heading, the
  milestone's), `Z` or Escape goes back. A forecast written before model 3 shows its finish bands alone and no
  `crit.`. The text twin: `brain tui --once --tab milestones --view trajectories --zoom <milestone>`
  (`wi-brain-tui-trajectories-items`).

### Fixes

- `tests/test_resources.py` no longer fails when a run crosses midnight UTC: the module took its ledger day from the
  clock at import while `Sampler.tokens_today()` read the clock again, so the fixtures' tokens fell on yesterday.
  The sampler's clock is now frozen for the module, and a new test moves it across midnight with the ledger
  unchanged (`wi-brain-engine-debt`).
- `brain decision answer ID CHOICE --dry-run` and `--batch ... --dry-run` wrote the answer: the flag reached `ask`
  and `--captured` only. They now run every check, print the DDR as it would be written (`--batch`: each answer) and
  write nothing (`wi-brain-decision-answer-dry-run`).
- An answer recorded by hand (`brain decision answer ID CHOICE`, `--batch`) now settles the question tool's capture of
  that DDR in the recorded ledger: the same answer marked recorded, another one captured before it retired
  (superseded). `--captured --dry-run` listed such captures again, and `--captured` would have written them from the
  default branch while the answer by hand waited on an unmerged branch (`wi-brain-answer-marks-capture-recorded`).
- `docs_graph.md` no longer goes stale on main after every PR that touches a doc: its Last commit column shows today
  for a doc with uncommitted changes (a new one included), the day its commit will carry, instead of `edited`, which
  became a date once the PR merged and asked for one more views PR (`wi-brain-docsgraph-edited-loop`).
- `brain audit --json` is byte-stable across runs: the inventory's closure walks each file's edges in sorted order, so
  a unit's `chain` (how the closure reached it) no longer changes with Python's hash seed; a chain may read differently
  once, the first path in sorted order. `brain audit`'s per-repo checks are one function each (`REPO_CHECKS`), the
  findings unchanged; the selftime test of `brain perf --engine` no longer straddles two ISO weeks in the first minutes
  of a Monday UTC (`wi-brain-engine-debt`, batch 3).
- `brain forecast` dates a wave by the items in it now, as the cockpit's Tree counts them: an item carried into a wave
  counts in its range, one carried out of it no longer does (`brain.waves`' `items_of`;
  `wi-brain-forecast-starts-critical`).

### Changes

- **Optional, off by default**: nothing changes until the owner turns one on, by a PR of the brain once Upgrade step 1
  is done on every machine and in its CI (« Read by 0.7.0 only », below), or runs the command:
  - `config.json` `automation` (absent by default: every gesture of the automation catalogue at the engine's default,
    today's behaviour), `{"v": 1, "levels": {gesture id: manual, ask or auto}}`: `v` is required and 1; `levels`
    sets a gesture's level, which `brain automation list` and `brain automation explain` then report with its
    source. It turns on no gesture yet: no guard reads a level in this release. A level above the gesture's ceiling,
    unknown or unreadable reads `manual`; a floor gesture set above `manual` is refused by `brain config --check` and
    `brain check`; an unknown id, an unknown level or one above its ceiling is a note (an error in strict mode, CI). A
    `config.json` that `$BRAIN_CONFIG` names never raises a level above the one found without it
    (`wi-brain-automation-config`, « Added »).
  - `<BRAIN_HOME>/automation.json` (absent by default), the machine file of the same shape: it may only lower a level
    on that machine, never raise one; the engine never writes it. Its engine store, `automation`, is new: a brain that
    declares `classes` but not it gives it its suggested class, sealed, and `brain classes --check` and `brain check
    --all` note it without failing (`brain classes --suggest` prints its `classes.stores` lines).
  - `config.json` `overlap.roots` (default the neutral source's rules and procedures and the memory notes),
    `overlap.exclude` (default `**/MEMORY.md`), `overlap.warn` (default 20, in percent) and `overlap.min_shingles`
    (default 10): what the overlap warning of `brain check` compares and from which share it warns
    (`wi-brain-rule-overlap`, « Added »).
  - `projects.yaml` `standards.coverage` (absent by default: every applicable row scores 0, so the score is a floor):
    `{id: status}` or `{id: {status, by}}`, which `brain standards score` scores; `brain standards check` and `brain
    check --all` check it (`wi-brain-standards-score`, « Added »).
  - `personas.yaml` beside a store's `modules.yaml` (absent by default), a new format (`v: 1`): its presets, which
    `brain modules --personas` checks; `brain modules --check` (exit 1) and `brain check` (a warning) refuse its faults
    (`wi-brain-sigma-personas`, « Added »).
  - The `hardware-cad` pack's parts beyond its clauses of done: `from: engine` in `source/packs.yaml`, which `brain
    typologies propose` writes (`hardware-cad-pack`, « Added »).
  - xerj, a backend of the code index never chosen by default: the owner builds its binary (tier `code-index-xerj`,
    docs/code-index.md), then `brain index --backend xerj`, `--serve` and `--stop`; without it every code index
    command reads GitNexus as before (`wi-brain-code-index-xerj-backend`, « Added »).
  - `brain render --target cursor --home --write`: merges the machine-wide MCP servers into the user-level
    `~/.cursor/mcp.json`; `--write` alone still never writes the home folder (`wi-brain-render-user-mcp`, « Added »).
  - `config.json` `guards.owner_strict` (default false, as before): under it a session's disabling the core plugin is
    now refused too (below).
- **Read by 0.7.0 only**: an engine at 0.6.1 notes `config.json` `automation` and `overlap` and `projects.yaml`
  `standards.coverage` in read mode, keeping every default, and refuses them in strict mode (CI, `BRAIN_STRICT=1`); it
  reads neither `personas.yaml` nor `<BRAIN_HOME>/automation.json`. A brain sets one once every machine and its CI run
  0.7.0.
- **What a brain gets by itself**, with no key: the guard's archive case and the allow rules it bounds (Upgrade steps
  2, 4 and 5); the overlap warning of `brain check` in a brain's own root; an item of typology `hardware-cad` (or
  `hardware`, `engineering-product`) takes the pack's three clauses of done; the software catalog's five new rows
  (`brain standards`); `brain resume`'s and `brain digest`'s sections on the ADRs whose « Revisit if » is met;
  `brain forecast`'s model 3 (a `latest.json` written before shows its finish bands alone, and no `crit.`, until the
  next forecast); Enter on a milestone row of the Trajectories opens its items (its detail is one Enter further); an
  answer recorded by hand settles its capture; `docs_graph.md`'s Last commit column reads today for a doc with
  uncommitted changes, and a `brain audit --json` chain may read differently once.
- `guard.sh` without a Python that imports brain, the floor off, refuses `set_remote_control` and
  `set_session_permission_mode` and asks the card for `archive_session` (it let them through to the card before): the
  owner's allow rules never pass them unguarded. The guard's tool matcher gets a 30 s timeout (10 before), its git
  calls 3 s each: a hook Claude Code kills lets the call through. A machine with a locked floor runs
  `brain floor lock --apply` again for the new matcher: until then its allow rules for those tools are withheld.
- The allow rules a guard bounds wait for it (`brain.permissions.GUARD_REQUIRED`, fail closed): an allow rule that lets
  `set_remote_control` or `archive_session` through is withheld where the PreToolUse hooks Claude Code runs do not send
  that tool to the guard (a floor lock's managed settings, else the core plugin installed at user scope, enabled, hooks
  not all off; unreadable is unseen). `brain permissions render` leaves it out and lists it as expired
  (`install.ps1 -Apply` takes it out of the settings, its line `withheld`, the user render's JSON key `withheld`);
  `brain permissions check` fails on it, `brain check` and `brain doctor` warn of it. Such a rule is refused outside the user levels
  (engine, global, profile, machine): a project's settings are shared by every machine.
- The guards read the desktop app's session files at each call, never the index's cache
  (`brain.sessions.app_index(cached=False)`, `app_cache`), and refuse a session's write into those files, their
  folders (any account folder under `Claude-Data`, a new one too), that cache, a session's transcript or a folder
  that would bring one into the transcripts' folder, also through a hard link (`brain.guards.app_files`, category
  `override`, edit tools and shell writes). Under `guards.owner_strict` a session no longer disables the core plugin
  (`enabledPlugins` false in Claude Code's settings, `claude plugin disable` or `uninstall` of it).
- The archive case's git calls run with none of the hook's `GIT_` variables, no system or global config (but their
  line endings) and hooks off, 15 s for all of them, and only once the target repo's config declares no filter driver
  nor include and the checkout has no submodule nor nested repo (else the card): no program of the target repo runs
  in the hook.
- `brain audit`'s measure is split into one step each (the feature model, the closure's classes, the test evidence,
  the CodeRefs), and `cmd.documented` into a script's, a module's and a shim's test, every one at complexity 15 or
  under; the inventory is split by concern into `brain.inventory_python` (the text patterns and a Python file's
  facts), `brain.inventory_closure`, `brain.inventory_evidence` and `brain.inventory_stores`, `brain.inventory`
  keeping every public name; `brain audit --json` is byte-identical before and after (`wi-brain-engine-debt`,
  batch 4).

## 0.6.1 — 2026-11-23 — The release commands

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then run the installer's `-Apply` instead. This release
   adds `brain release apply`, which runs that `-Apply` in one gesture, but the engine installed before it (0.6.0) has
   no such command: this install is the installer's `-Apply` by hand, and `brain release apply` is the gesture from the
   next install on. Until then the commands this release adds are not there (`brain release tag`, `apply`, `status`
   and `verify`, `brain close`, `brain decision apply`, `brain gate`, `brain review rounds` and `stamp --high`, `brain
   test --changed --verdict`, `brain usage --by context`, `--by output` and `--by role`, `brain refresh --no-tidy` and
   `--no-clone`, `brain tidy --include-ignored`, `brain tui --once --view` and `--axis`), `brain cost audit --write`
   appends no record yet, and none of its optional keys is read. Do it on every machine and in the brain's CI before a
   brain sets one of them (`engine.clone`, `brief.ceiling`, `brief.agent_models`, `tidy.auto`): an engine at 0.6.0
   does not know them and its strict check refuses a `config.json` that holds one.
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered. Until then a session keeps
   0.6.0's `guard.sh`: its pre-filter does not start the guard for `brain release tag` or `brain release apply`, nor
   for a release command whose program is a word it cannot resolve (`$b release ...`), so the two new owner gestures
   reach the owner guard, and not only the command's own refusal, only in a restarted session.
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one until then. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`:
   each local checkout of `public.repos` in the registry); by hand, run `brain check --public --history` in each
   public repo's checkout they skipped (uncommitted work, named in their output) or outside the registry, before its
   next push.

Nothing to run for the rest: no schema moved (`config.json`'s grew by optional keys only), and nothing this release
adds refuses more than 0.6.0 did without a key or a command of its own. One default acts by itself: `brain refresh`
now applies the merged-and-clean part of `brain tidy`'s plan (`tidy.auto`, on by default: the stale worktrees on a
merged branch, the merged local branches; never an unmerged branch, a dirty, locked or leased worktree, nor one
holding files git ignores), and fast-forwards the engine clone when it is on its default branch and clean (never a
switch, a reset or a stash). `--no-tidy` and `--no-clone` skip them once, `tidy.auto: false` turns the first off
(« Changes »).

### Added

- `brain cost audit --write` also appends its record, one JSON line (`v: 1`), to
  `<BRAIN_HOME>/usage/<project>/audits.jsonl`: the window, its sessions and cost, the estimates' error (backtests,
  the share within x1.5, the typical factor, the window's items and how many were off) and the context counts. The
  audit gains a section « Context against the budgets »: the sessions whose brief gave a context budget, how many
  passed 80 % and 100 % of it, and the sessions that peaked above 400k with their cost. The weekly task's command
  is unchanged; the records are the week-by-week series a KPI reads (`brain.auditrecord.series`: the `v: 1`
  lines, one per window, the last line of a window winning; a torn line or a byte that is not UTF-8 is skipped).
- `brain digest`'s token cost section names the latest cost audit: its window, the estimates' typical error, the
  sessions past their budget, and its file.
- `brain usage --by context` and `--by output`: where the tokens go, at zero token from the ledger (the scanner's `SCAN_V` 5 adds a row's `spend`). `--by context`: the cost by token kind and the context reloads, the base (first message's context) of the sessions and their agents, the messages and their cost by context bucket per role (coordinator, sub-session, session; the agents apart), and the hand-over simulation at 300k, 400k and 500k (a fresh session restarting at 120k, `--handover-usd` per hand-over, default 3) with the ceiling that saves the most per role. `--by output`: each kind of output put into the context (a tool's or command's result, prompts, attachments, a hook's context) by its downstream cost, the main threads and the agents apart (`wi-brain-cache-report`).
- The owner's engine clone kept current: `brain refresh` fast-forwards it (`git fetch`, then `git merge --ff-only`)
  when it is on its remote's default branch, no tracked file has a change, no merge, rebase, cherry-pick or revert
  is in progress and the remote brings no file it ignores here; otherwise it says why in one line and leaves it as it
  is: never a switch, a commit, a reset or a stash. Each git call is bounded (60 s, its process tree stopped). The
  clone is `config.json` `engine.clone` (optional, new: absolute, `~` or relative to the config's folder; set it once
  every machine and CI run this release), else the registry's checkout whose remote is `engine.repo`; `--offline` or
  `--no-clone` skip it (`brain.engineclone`; `wi-brain-clone-autopull`).
- `brain close ID --pr "repo #N" [--outcome T] [--journal-title T] [--no-tidy] [--write] [--json]`: an item's definition of done from its merged PR in one command, at zero token (brain.closing): the item closed done with the PR and its merge's date, the journal's line, the features the PR names (`feat-x: have`) set, its changelog fragment checked, the milestones it leaves with no open item listed with their trigger, and the PR's merged branch and its worktree removed through `brain tidy`'s plan; the plan first, `--write` refused while the PR is not merged (README, « An item closes with its evidence »).
- `brain decision apply [ID]... [--spec S] [--title T] [--date D] [--write] [--json]`: the answered decisions applied at zero token but the prose (brain.answerapply): the ADR's skeleton appended to the decision log (its Context from the questions, its Decision from the answers and their options' consequences, its Why and Revisit if left TODO for the session), a `decided_by` edge and `props.decided_<date>[_<code>]` on each item a DDR names, the answers table inserted into the spec's section that first mentions the first code, then each DDR acknowledged and archived; the plan first, `--write` applies it (README, « The session that asks the owner records the answers »).
- `brain gate`: the pre-push checks of a branch in one call, on the checkout here (or `--repo-dir`): clean (nothing
  left out of HEAD, untracked files included), merge-check (a fresh base merged in, nothing of it lost), review
  (HEAD's review stamp, no finding open, or carried by git's own merge of the base), views (a graph store's views
  regenerated and the store checked: `brain refresh --offline`; a view it rewrote is a change to commit), audit
  (`brain audit --diff`: 0 NEW, 0 LEFT), public (a public repo's HEAD stamped by `brain check --public --history`, a
  valid stamp kept) and tests (`brain test --changed`, `--strict` for the whole suite when the selection widens).
  Every step runs (`--fail-fast` stops at the first failure; `--skip STEP` skips one, and the verdict then says
  INCOMPLETE with exit 1: a skipped check is no pass); the brain steps run with the engine running the gate,
  `--python` names the tests' interpreter and `-n N` their workers; each step's command and output go to a log
  file under `<temp>/brain-gate/<run>/` (or `--logs`, the newest 20 runs kept), the report to `verdict.json`, and
  three lines say what passed, what failed and why, and the next command.
  Exit 0 only when every step that applies passes, 1 otherwise, 2 when it cannot start (not a git checkout, a
  `--base` that is a commit neither here nor on its remote); `--json` for the report
  (brain.gate, brain.verdict).
- `brain handover check` gains a `children` line: each session the checked one started, archived, detached or
  blocking (any other: the app archives a parent's side sessions with it and refuses while one works), with what a
  blocking one needs; its `predecessor` line says to archive the predecessor only once none of its children blocks,
  and lists those that do (only the session that started a child may detach it). The successor's brief says so.
  `--json` adds `children`, `blocking`, `parent_children`, `parent_blocking` and `parent_archived`; the exit code is
  unchanged (`wi-brain-handover-detach-children`).
- `brain check` warns of an open item whose text says it waits on the owner (« waits on Ada's install », « pending
  Ada's answer », « en attente de … du propriétaire ») while no `props.open`, `props.external_blocker` or pending DDR
  carries it, with the `brain item set` command that records the wait; a warning, never an error. The owner's names
  come from `identity.owner` and `identity.display_name`; history props, quoted text and general phrasings (« with
  Ada's go ») are left alone, and `props.owner_wait_checked` marks a sentence that is no wait
  (`brain.ownerwaits`, `wi-brain-owner-waits-check`).
- `brain release apply`: the install in one owner gesture, once the pin PR merged: the checkout's pin checked against the default branch's, the brain's installer
  (`config.json` `engine.installer`) shows its plan, one y (`--yes`), then in order, stopping at the first step that
  fails and saying which: its `-Apply` in the owner's terminal, `brain --version` of the new engine
  (`<BRAIN_HOME>/venv`'s) against `engine.pin`, the engine clone fast-forwarded when on its default branch and clean (`brain.engineclone`; `--offline` leaves it),
  `brain release verify` (`--no-tests` passed on), the open sessions of this machine named, to restart (nothing is
  restarted). A brain without an installer of its own is refused (`brain update` is its gesture). An owner gesture
  (`brain.gestures`, category release, never queued): refused in an agent's session after the installer's plan, and by the owner
  guard; `brain release status` names it as the install's next move (docs/release.md, « 4. The pin and the
  machines »; `wi-brain-release-apply`).
- `brain release status [X.Y.Z]`: where a release stands, at zero token: its wave closed, the version PR merged, the
  tag cut and signed, the pin PR merged, the engine installed and verified on this machine, each done, pending or
  unknown, then the next step and whose it is (`--offline`, `--json`); `brain release verify`: the after-install
  checks in one call (the engine against the pin, `brain probes`, `brain classes --check`, the brain's tests), each
  logged under `$BRAIN_HOME/release/`, recorded for `status` (docs/release.md, « Where a release stands »;
  `wi-brain-release-status`).
- `brain release tag vX.Y.Z`: the signed release tag in one owner gesture, from the engine checkout: its plan, one y
  (`--yes`; `--json` prints the plan), then the runbook's lines in order, stopping at the first that fails and saying
  which: `git switch main` (`--branch release/X.Y`; refused while a tracked file has changes), `git pull --ff-only`,
  the tag not on the remote yet, HEAD the version PR's merge commit (its message, both `__version__` moved by it,
  the CHANGELOG heading whose theme makes the tag message), `brain check --public --history` then `--private-text`,
  `git tag -s` (the owner's passphrase), the tag verified against the planning brain's allowed signers, the push of
  the verified tag object; a rerun resumes. An owner gesture (`brain.gestures`, category release, never queued):
  refused in an agent's session after its plan, and by the owner guard; `brain release status` names it as the
  tag's next move. The release that adds it is itself tagged by hand (docs/release.md, « 3. The tag »;
  `wi-brain-release-tag-command`).
- `brain review rounds PR`: the review rounds of a PR from its stamps (one per head: findings, high, fixed, contested, open) and the stop rule: not converging when the high findings have not halved over the last 3 rounds (`--rounds N`), the next step a structural decision rather than another round; it says, never refuses. `brain review stamp --high H` records a round's high findings (else the note's high lines are read) (`wi-brain-review-convergence`).
- The model of each agent role: config.json `brief.agent_models` (`{role: model}`, default `{"verify": "sonnet"}`: the verifiers and skeptics on the smaller model, every other role on the session's), printed by `brain brief`. The token ledger records each agent's role (a workflow agent's label before its colon, else its phase; a subagent's type) and model (the scanner's `SCAN_V` 6), and `brain usage --by role` lists the agents by role with each model's count and how many ran off the map, those whose model is unknown apart; the agents of one label are counted under each of their roles (`wi-brain-review-model-routing`).
- `brain test --changed --verdict`: the verdict mode of the targeted tests, for a session that would otherwise run a
  long suite in the background and poll it. The selection and pytest's whole output go to a log file
  (`<temp>/brain-test/<run>/pytest.log`, the newest 20 runs kept, or `--log FILE`); the run blocks until it ends or
  its deadline (`--deadline S`, 540 seconds by default, under a shell tool's ten minutes), when its process tree is
  stopped and the exit code is 124 (an interrupt stops it too); three lines come out: PASSED, FAILED or TIMEOUT with
  pytest's counts and the log, the failed and erroring tests' ids, the next command (the run's own flags kept).
  `--json` adds them to the selection's JSON ([docs/tests-graph.md](docs/tests-graph.md)).
- The cockpit's Milestones tab gains its Tree view, the backlog's WBS (`v`; `brain.planviews`, `brain.tui_plan`):
  era › milestone › item, or with `g` era › wave › item (a carried item in the wave it is in now), each milestone's
  items done out of its live items through its sub-milestones, its bar and its p10–p90, each item's state, priority,
  gates and band, the done items folded; the dates read from the last `brain forecast`'s `latest.json` (re-read when it
  changes), never recomputed. The tree's axes are data (`cockpit.MODES`), the axis kept in `tui.json` with the tab's
  view; `brain tui --once --tab milestones --view tree [--axis waves]` prints it, and `--view` prints one view of a
  tab (`wi-brain-tui-plan-tree`).
- The cockpit's Milestones tab gains its Trajectories view, the Gantt as bands (`v`; `brain.planbands`,
  `brain.tui_plan`): one row per milestone, era and wave the last `brain forecast` dates, sorted by its median, `▒`
  p10 to p80, `░` p80 to p90, `█` the median, the band stopped at the 6-week horizon with `▸` where it goes on; the
  gates (`◆` go/no-go, `⧗` calendar, `⚙` hardware, `⇢` another project), why a milestone is not dated, « (no
  milestone) » and the backlog's flow, the notes wrapped rather than cut; UNCALIBRATED until judged, read from
  `latest.json`, never recomputed. `[` `]` change the scale, `←`/`→` pan a week up to the horizon, Enter opens a milestone's detail, and Enter on a Tree milestone opens its row
  there; `brain tui --once --tab milestones --view trajectories` prints it (`wi-brain-tui-trajectories-bands`).
- The Milestones Tree's waves axis shows where a wave stands (`wi-brain-tui-waves`): a pending wave's open items sit in
  its lots, by round, as `brain wave plan` cuts them (brain.lots: lots that share no file but hot ones, rounds at the
  caps in force), each lot named by its round, its number and the chain of its first items; the items carried in come
  first among the rest; each item shows the wave it was carried from (`↩`), its PR (`props.pr`) and the live session
  whose report names it, redrawn when the sessions change. `f` keeps the P0 and P1 items alone and what holds them,
  each lot's and group's count and each lot's chain of what it still holds. `brain tui --help` describes the axis.
  `brain.waves.build` gives the plan of nodes and edges already read.

### Fixes

- `brain test --changed`: a pytest run killed by a signal (a negative exit code on POSIX) counted as a pass, the
  worst code being taken with `max()` against 0; it is now 128 + the signal (`brain.targeted.exit_code`), so neither
  the targeted tests nor the merge queue's step can pass on a killed run.

### Changes

- `brain brief` starts every task class at 400k: the strategic class's default budget was 800k. A budget above
  config.json `brief.ceiling` (new, default `400k`), from `--budget` or a class of `brief.classes`, is warned about in
  the brief's warnings: it is the expansion step of an unfinished task, not a start (a message costs two to three
  times more above 400k of context).
- Each command module declares its own phase (`PHASE = "early"` or `"both"`; none for a run-only command), its
  aliases (`ALIASES`) and its `NO_PROJECT`, and `brain.commands._registry.undeclared()` lists a module whose
  declarations disagree with its handlers or its parsers; `tests/test_cli_registry.py` reads them instead of its
  shared EARLY and BOTH lists, so two PRs that each add a command no longer conflict there
  (`wi-brain-cli-registry-declared`).
- `brain forecast` keeps both parents of an item that is part of a wave and of a thematic milestone: each item row of
  `--json` and `latest.json` carries `milestone` (its thematic milestone: the first not of kind wave, an era included),
  `wave` (the one it is in now: the wave its `props.carried_to` names once the planned one closed, else its own) and
  `parents` (every milestone it is part of, and that wave), additive keys of format 1; before, the last `part_of` edge
  won.
  « (no milestone) » now counts the open items with no thematic milestone, those in a wave alone included, and the
  slip a day of waiting costs (`brain queue`, `brain detail`) reads every milestone of the item, the tightest first
  (`wi-brain-forecast-two-parents`).
- `brain tidy` is applied where work ends, not only reported. `brain close ID --pr "repo #N" --write` removes the PR's
  head branch and its worktrees at once: the PR's merge stands for tidy's 24-hour idle rule, so a worktree made with
  `git worktree add` that no desktop-app session knows no longer waits a day (never an unmerged branch, a dirty,
  locked or leased worktree). The head branch counts as merged when its tip is on the head commit the PR merged (gh's
  `headRefOid`), so a squash or rebase merge is tidied too; a tip with commits the PR did not merge is kept. The one
  the shell stands in is kept, and the output names the `cd` out of it; a worktree kept says why, after `--write`
  too. `brain item close --pr` prints that `brain close` line.
- `brain refresh` first applies the merged-and-clean part of `brain tidy`'s plan of its projects' repos while the new
  `config.json` key `tidy.auto` is on (the default): the stale worktrees on a merged branch or detached on a commit the
  default branch holds, the merged local branches, the worktrees whose folder is gone; never origin's branches, an
  unmerged branch, a dirty, locked or leased worktree, nor the current folder. A failure is a warning line, never a
  failed refresh. `--no-tidy` skips it once; `tidy.auto: false` turns it off. The refreshes that `brain gate`,
  `brain ship` and the answers' worktree run pass `--no-tidy`: a check never deletes.
- Neither `brain close` nor `brain refresh` removes a worktree holding files git ignores, which `git worktree remove`
  deletes without asking (a hand-placed `.env`, local data, outputs; caches and virtual environments such as
  `__pycache__` or `.venv` aside): it is kept and the paths are named. `brain tidy --apply` keeps it too (the
  coordinator's scripted step after an archive) and says so; the new `--include-ignored` removes it with those files,
  which its plan names under the worktree. An ignored junction or folder link is not counted: tidy unlinks it first,
  never following it.
- The close-item procedure's step 5 removes the worktree with `brain close`, never by hand, and the coordinator runs
  `brain tidy --apply` on a child's repos right after archiving it; the brief's after-merge lines say so.

## 0.6.0 — 2026-11-18 — Typology packs, the merge queue and session provenance

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then run the installer's `-Apply` instead. Until then
   the commands this release adds are not there (`brain ship`, `brain migrate`, `brain access explain`, `brain
   sessions self`, `brain public deny render`, `brain typologies packs` and `propose`, `brain vault canary --due`)
   and none of its optional keys is read. Do it on every machine and in the brain's CI: step 4 needs both before the
   next session record is committed, and an engine at 0.5.1 does not know this release's keys (« Read by 0.6.0
   only », under Changes).
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered. Until then a session keeps
   0.5.1's `guard.sh`: its pre-filter lets through, without starting the guard, an assignment of a variable the
   locked floor watches in a shape it did not read (`BRAIN_HOME=x claude`), an owner's gesture spelled with quotes or
   escapes (`b\rain`, `"us"age`) or with a word it cannot resolve, and a call that names the machine's token file; and
   a `BRAIN_CONFIG` there still lowers the floor that the config.json found without it holds. So the opt-in guards of
   this release (`floor.refuse` and `floor.only` as they now read, `guards.gestures_wide`,
   `guards.refuse_token_read`) hold in full only in a restarted session.
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one until then. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`:
   each local checkout of `public.repos` in the registry); by hand, run `brain check --public --history` in each
   public repo's checkout they skipped (uncommitted work, named in their output) or outside the registry, before its
   next push.
4. **Every machine and the brain's CI on this engine before an SR with the new fields is committed.** An SR the Stop
   hook writes now holds `provider`, `harness`, `account` and `plan` (the SR schema moves: four optional fields under
   `v` 1, `wi-brain-sr-provenance-fields`): an older engine reads them with a note, keeps them when it rewrites the
   record, and refuses them in strict mode (CI, `BRAIN_STRICT=1`). Pin the brain's CI to this release and update each
   machine (`brain update`, step 1) first; until then `brain record check` in a CI at 0.5.1 fails on each new session
   record, so review the session records on a machine that runs 0.6.0 and commit them once the CI runs it too.

Nothing to run for the rest: what this release could newly refuse is off until the owner turns it on, each behind an
optional key or a command of its own (« Optional, off by default », under Changes). Without
`guards.gestures_session_markers`, `projects.lifecycle_strict` and `projects.ids_strict`, and with
`guards.gestures_wide` and `guards.refuse_token_read` off (the MCP server now reads them too), the engine refuses what
0.5.1 refused. The members.yaml schema moved too, by optional fields a brain writes by hand only (« Read by 0.6.0
only », under Changes). Two engine stores are new, `ship` and `migrate`: a brain that does not declare them gives them
their suggested class, sealed, and `brain check --all` notes them without failing (`brain classes --suggest` prints
their `classes.stores` lines).

### Added

- `brain migrate --plan` / `--apply`: the engine's migrations of its own formats (the brain's `config.json` and this machine's truth-local files under `$BRAIN_HOME`): one registry of step functions per format and version, `brain.migrations`, which the readers use too (`brain.stateio.load` and `brain.config.load` run a file's pending steps in memory, so no command saves a file at a version its data does not have; a file no step reaches is behind, read-only); the plan read-only, the apply a backup of each file first, one atomic write per file (its integrity sidecar with it), each step logged in `$BRAIN_HOME/migrate/applied.jsonl` with its backup (a new engine store, `migrate`, class sealed); a file's own `v` says what is pending, so a second run applies nothing, and the first failure leaves its file as it was. A config.json with changes not committed, or whose git status cannot be read, is refused; an engine run from a source folder refuses `--apply` on the default home unless `--dev-engine`. `brain update` prints the migrations pending and applies none. No format has broken yet: the engine ships no step today (docs/formats.md, « Migrations »; `wi-brain-migrate`). `--apply` runs with `config.json` `engine.pin`'s engine only, as `brain sync` (`--force` writes anyway).
- `brain ship PR`: a local merge queue. A session queues its PR (`<BRAIN_HOME>/ship/queue.json`, once per repo and
  number; a PR of another repo than the checkout's refused) and stops; `brain ship --run`, the merger, takes the lock
  `<BRAIN_HOME>/locks/ship.lock` (one per machine, kept while its process runs, a dead holder's broken, never on an
  untrusted file system) and ships the queue in order: the merge gate (its `fresh` check answered by the catch-up; a
  fork PR or a branch that is the base refused), main merged into the PR with the merge driver, the views
  regenerated once and `brain check`, `brain merge-check`, the targeted tests with `--strict`; a caught-up head is
  stamped by the public check before its push, its CI awaited and the merge gate run on it again with nothing
  waived; then `gh pr merge --match-head-commit` and the PR read back. Every `--batch N` PRs merged per repo and base
  the full suite runs once, a confirmed bisection names the culprit when it fails, and the red base's PRs wait until
  `--run --force`. `--list [--json]` shows the queue, `--run --dry-run` the plan. A new machine store, `ship`
  (sealed, truth-local); starting the merger as a service is left to the owner.
- `brain merge-ready`: a head that only merges the base into a reviewed head (git's own merge, nothing resolved by
  hand) carries that head's review stamp.
- An atomic state write (`brain.stateio`) retries for a second when Windows refuses to replace a file another
  process holds open.
- Access, the doctrine (`brain.access`, read only: nothing is refused by it yet): `members.yaml` grows `groups`
  (people and groups, nested, never a cycle) and grants on nodes of the scope tree (`group` or `person_id`, `scope`,
  `grade`, `since`, `until`); the grades `viewer` < `contributor` < `maintainer` < `owner` (read, propose, write,
  administer) and the capability roles `decider`, `releaser`, `auditor`, their labels renamed by `config.json`
  `grades`; a grant holds down the tree by union, the highest grade winning. `brain check` and `brain identity check`
  add the references (an unknown group, member, node or grade, a cycle, a grant that grants nothing) to the identity
  findings: warnings, errors under `identity.require_signed`. `brain access explain PERSON [--scope REF] [--client C]`
  prints a person's grade on a node with the grant behind each verb, and an agent's reach (read and propose at most).
  A solo brain sees no change. The fields need 0.6.0 on every machine (`docs/formats.md`).
- `brain sessions self [--json]` prints this session's own app id (`local_...`), the one a report to its coordinator
  is signed with; it refuses (exit 1) a malformed id and one inherited from another session's shell (a `claude`
  started there), as the record stamps do; `brain brief` says to read it there (or with the app's get_session `self`), never to sign with the
  coordinator's id or the shared notes folder's (`wi-brain-brief-own-id`).
- `brain vault canary --due HH:MM` seals only when the day's canary of a daily run at HH:MM is not done: a recipient
  with no canary sealed to its current key since the latest HH:MM (local time), a failing one, one within 2 hours of
  `canary_hours`, or this machine's key not having opened its own since; it says why, else prints `canary not due`
  and exits 0. A schedule `{command: vault canary --due 07:30, at: '07:30', at_logon: true}` seals at 07:30 each day,
  catches up at the first logon after a boot a run the machine was off for, when the Task Scheduler's
  `StartWhenAvailable` does not, and never seals twice a day (`wi-brain-canary-boot-catchup`, docs/vault.md).
- The code index as an adapter (`brain.codebackends`, `docs/code-index.md`): `brain index`, `brain code-map`,
  `brain impact` and `brain health code-index` pick a backend, GitNexus (the default, the code authority for search)
  or codebase-memory-mcp (`brain.cbm`: its binary under `$BRAIN_HOME/code-index/cbm`, run as a stdio MCP server for
  the time of a command), each declared in the tier registry (`code-index-gitnexus`, `code-index-cbm`) with its
  fallback. `brain impact` on a worktree asks codebase-memory-mcp first (`detect_changes` on the checkout in place,
  no push needed) and each is the other's fallback; `brain index --backend cbm` indexes the declared repos in place
  and is the default when no stack declares `index:`; `--backend gitnexus|cbm` names one. The engine sets CBM's
  `ui_enabled`, `auto_watch`, `watcher_enabled` and `auto_index` to false before every session and `brain health
  code-index` says `UNSAFE` when one is on (`wi-brain-code-index-adapter`).
- `brain coverage --from-ci [--cwd DIR]` reads the CI's coverage data of the HEAD of the checkout that holds `--cwd`
  (the `coverage-data` artifact of its successful push run on the default branch, workflow `ci.yml`, through `gh`;
  never a pull_request run, which measured another tree): the map's refresh after each merge, in a clean checkout at
  the merged commit, that one checkout giving the commit, the clean check and the sources; it says when the run is in
  progress or failed. `--from` now reads a data file against the checkout that holds `--cwd` (a worktree's paths are
  its own, no longer dropped as outside the registered checkout nor prefixed with a nested worktree's folder), and
  says so when none of its files is under that checkout; a relative `--cwd` is read from the top of the current
  folder's checkout for both; `--run`, `--from` and `--from-ci` exclude one another. `brain test --changed` also
  selects, on any Python change, the test modules that read the package's sources as text (a glob of `*.py`, `*.sh`
  or `*.ps1`, a walk or a listing of a folder, or a `# brain: scans-sources` line), which no coverage context links to
  the module they read (`wi-brain-coverage-map-refresh`).
- `brain public deny render --format gitleaks` (`wi-brain-deny-gitleaks-render`, brain.denyrender): the deny list
  (config.json `public.deny`, the scope tree's and the derived terms) as a gitleaks configuration for a pass of
  its own (or extending `--extend PATH`), one rule per category matching each term as `brain check
  --public` does; a plan that never prints a term, then `--apply`: an atomic, idempotent write, mode 600, refused
  inside a git repository (default `$XDG_CONFIG_HOME/brain/gitleaks-private-patterns.toml`).
- `brain audit` reports a stale waiver: `waive.stale` (P2, never in the scout; ruleset 13) is a glob of a repo's
  `waive:` in `projects.yaml` that matches no file of the repo's tree. Remove it, or fix the glob to the files it
  means (docs/tests-graph.md, « What the audit measures »). The trend leaves it out of its past weeks.
- The floor's ACL step (`wi-brain-floor-acl-lock`, `brain.flooracl`): on a floor-only machine with config.json
  `floor.acl: true` (off by default; Windows), `brain floor lock --apply` also denies the account the sessions run as
  (`--account <SID>`, a user's, which the plan, printed in a normal terminal of that account, puts in the elevated
  command line) every write, delete, ACL or owner change of `~/.claude/settings.json` and `settings.local.json`, of
  `~/.claude/hooks`, `skills`, `commands`, `agents` and `plugins` and all they hold, of the `.claude` folders, settings
  and customization of the brain's projects, and every removal of those through `~/.claude`. What is missing is made
  first, the owner of each path becomes Administrators, no command follows a link (a link among the paths refuses the
  step), the apply checks each deny entry and records the paths in the lock file; on each call the guard then refuses
  every call while one is missing, writable or not the administrators', while the session's account is not the
  locked one or `CLAUDE_CONFIG_DIR` is set. `brain floor status` says whether each is held; `brain floor unlock
  --apply` lifts the account's deny entries first (`--account` when the lock file cannot be read), the ownership
  staying the administrators' (`takeown` from the owner's terminal gives it back). While locked, Claude Code's own
  writes there fail (docs/guards.md, « The ACL step »). Each path's ACL is written on its own handle (never a link's
  target) with nothing propagated, before any deny of the account lands on it, the elevated token's backup and restore
  privileges asked for a relock and the unlock: the step runs as the account it denies.
- The governor's memory cap in GB of commit left (`wi-brain-governor-memory-headroom`): config.json
  `usage.guard.memory_free_gb` (default 0: the percent, as before) refuses a new session or workflow under that
  many GB of commit left (Windows: the commit limit minus the commit charge; elsewhere MemAvailable plus SwapFree),
  the percent then not read: a fixed page file keeps it at 91-94 % with 25 GB of RAM free. `brain usage guard`,
  `brain status` and `brain lots` show the commit left when it is set (docs/guards.md, « The usage governor »).
- The machine's IPC token kept from sessions (`wi-brain-ipc-token-read-guard`): under config.json
  `guards.refuse_token_read: true` (off by default), the owner guard's new check `token` (`brain.tokenguard`) refuses
  a session's `Read`, `Grep`, tool edit or shell call that reaches `<BRAIN_HOME>/ipc/token` (or
  `$BRAIN_IPC_TOKEN_FILE`): any program naming the file, its folder or `<BRAIN_HOME>` itself but the ones that read
  only a name or metadata (and those too in a pipe), through wrappers and nested shells, a redirection, a glob, a
  link, a PowerShell list or join, inline code or a heredoc that names it; Read and Grep through a new opt-in hook,
  `tokenguard.sh`, which `brain render` registers only when the key is on. The MCP server runs the check under the same
  key, and redacts the token from every answer whatever the key (docs/guards.md, « The machine's token »).
- `brain alerts`, `brain status` (without `--quick`) and the cockpit's probe raise a dirty main checkout: a registered
  repo's main checkout with modified or untracked files (`git --no-optional-locks status --porcelain`, 10 s at most;
  ignored files and `.claude/worktrees/` left out) is `checkout:<repo>` at warn, naming the first files and the last
  session whose working folder it was; one git cannot read is the same key at info, or keeps its last known alert
  when it was dirty; one checkout spanned by several projects alerts once, in the project whose root it is; a
  project's `alerts: levels: {checkout: ...}` sets the dirty level (`wi-brain-main-checkout-clean`).
- Each decision pin has a public alias, which a public repo's PR body says in place of the private decision's id
  (`Keeps <alias>`, `Overrides <alias>: why`): its `alias` (`brain adr pin ID --alias NAME`, refused when the public
  check would refuse it: the shape of a graph id, a decision's id, the words of an ADR's title), else `pin-` and 8 hex
  digits of the id's sha-256. `brain review check` (its pinned lines and every block), `brain merge-ready` and `brain
  impact --diff` give it; `brain check` warns on an alias the public check would refuse (the computed one answers in
  its place: the pin stays in the gate) and on one alias given to two decisions; `brain adr pin` takes `--touches`
  only for a new pin, and says which alias a new `--alias` replaces. An engine older than this one reads the same
  `pins.yaml` (it keeps the `alias` key) but its gate does not take `Keeps <alias>` (`wi-brain-pins-private-ids`).
- `brain init --examples` writes, for a person, `scopes.yaml` with the default spheres `pro`, `personal` and `academic` (the scope tree's first level, SCOPE-1) and its view; a team gets none. `brain project add` asks the qualification's five questions (spec-brain-product-lifecycle 3.10) by its plan, by options (`--profile`, `--kind`, `--stage`, `--floor`, `--team` with `--template`) or in the terminal (`--interactive`), and writes the answers to the entry's `lifecycle` (`profile`, `typologies`, `stage`, `since`); `brain check` reads `lifecycle.stage`, `shape` and `profile` against their catalogs, an unknown value a note, an error in strict mode under config.json `projects.lifecycle_strict: true` (optional, off by default) (a standards stage written there is named with the stage it reads as). The spheres follow the `identity.kind` of a `config.json` already there, leave out one whose id a project holds (`--name pro`) and name it, and their view reads the new brain's own files only; with `--template`, `brain init --stage` takes the standards stage the entry's stage reads back as (`launch`: `v1`); `since` is the local day; `--read` takes `--floor` alone, said in the plan; `--interactive` asks once the options are checked, and an input that ends reads as no terminal; `brain project add` reads the tree of the brain it edits, whatever `$BRAIN_SCOPES` names (`wi-brain-project-add-spheres`).
- Project ids, the doctrine (`brain.projectids`): a project's key in `projects.yaml` is its id, frozen at birth; new
  keys `aliases` (the names it had: `--project` and a scope reference resolve one to the id, with a notice on stderr),
  `label` (a short display name) and `status` (`active`, or `merged`, `split`, `became-process`, `archived`: a
  tombstone, the entry of a project that ended, which no command loads and whose id and aliases are never reused),
  documented by `brain projects --keys`; `brain projects` shows them and lists the tombstones. `brain check --all`
  refuses an alias that is another node's id or alias (projects and the containers of `scopes.yaml`, which take
  `aliases` too, are one namespace), and a tombstone that still holds a live key; it warns, never fails, on an id
  that is not kebab-case (frozen as it is), and when a project's repo has no `name:` while its graph's ids name a repo
  no registered one answers to (a clone in another folder). `brain project add` never mints a registered name or a
  container's id, and under config.json `projects.ids_strict: true` (optional, off by default) takes 2 to 40
  characters only and never another node's alias. A private project's aliases and label, and a tombstone's names, join the derived deny terms and
  those of `public.deny_from_tree`. A test holds that no engine code reads a project from a node id. A tombstone needs
  0.6.0 on every machine (`docs/formats.md`).
- `brain project new` plans what the answers propose beyond the registry (`wi-brain-project-wizard-pack`, its third
  slice): the typology packs its kinds meet and their parts (each pack's procedures, MCP servers and the guards it
  turns on, the core's hooks, the template's CI workflows) and its judgement (clauses of done, one-way doors, roles,
  gates by stage), written by `brain init` into the project's `CLAUDE.md` as a section « What it produces »; then
  `--apply` runs, after `brain init`'s files, `brain --root DIR typologies propose NAME --apply`, `brain --root DIR
  render --target claude --write` and `brain --root DIR --project NAME render --target agents --write` (its
  `AGENTS.md`), each logged as the owner's step in the setup ledger (`via: project-new`); a step that fails does not
  stop the next and the run exits 1 naming it. A folder's own `CLAUDE.md` or `AGENTS.md` is kept, and the plan says
  so. In a folder that holds the brain already the parts are planned against it and never run (`--apply` exits 2
  while a step is left, and says so). `brain typologies propose` no longer lists a standards profile the project
  meets through a sub-profile (a `cli` selection meets `software`).
- `brain project new` asks the languages and tools and the data (`wi-brain-project-wizard-tools`, its second slice):
  `--lang py|ts` and `--tool SLOT=TOOL` (each check's slot takes the language's usual tool unless named, `none` for
  none; `brain.langs.TOOLS`) write the brain's own repo's `lang` and `tools:` (each tool's report and format), `--floor
  CLASS` or `--residency` its `classes: {floor}` (a floor the brain's own stores are under, which `brain check`
  refuses, is refused by the plan with the stores it names), `--personal-data` the privacy rows into its standards
  selection's `include` (merged into the template's own); the plan shows the tools with their commands, the reports
  the template's CI does not write, the standards rows required at its stage, those its tools run and those its
  language leaves uncovered, and a re-run shows what the answers change in an existing entry (each slot's tool,
  report and format). The Python defaults for the tests and the coverage are the reports the code templates' CI
  writes (`reports/junit.xml`, `reports/coverage.xml`, cobertura).
- The owner's gestures matched wide (`wi-brain-schedule-guard-launchers`): under config.json `guards.gestures_wide:
  true` (off by default), the owner guard refuses `brain schedule install --apply` (and every gesture of
  `brain.gestures`) through words it cannot resolve (`brain schedule install $FLAG`, `brain schedule $x`, `brain $x`,
  `& $brain ...`, PowerShell's `@a` and `@('--apply')`), through Python's inline code that drives brain's modules
  (`python -X utf8 -c "... main(['schedule', 'install', '--apply'])"`, the code's own arguments read too), and a call
  that clears an agent session's markers (`CLAUDECODE= ...`, `env -u`, `unset ${!CLAUDE*}`, `export -n`,
  `$env:CLAUDECODE = ''`, `Remove-Item Env:CLAUDE*`, .NET's environment calls); `brain usage allow` and `brain vault
  reseal --apply` then refuse themselves in an agent's session as under `guards.owner_strict`. guard.sh's pre-filter
  reads a command's quoted and escaped words (`b\rain`, `"us"age`, `ins''tall`) and starts Python for a brain command
  with a word it may not resolve. The MCP server matches wide under the same key (docs/guards.md, « The owner's
  gestures »).
- Under config.json `guards.gestures_session_markers: true` (optional, off by default), the gestures that act
  (`schedule install --apply`, `update`, `uninstall --apply`, `queue apply`, `handover root`) refuse themselves while
  any agent marker is set: `CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT`, `BRAIN_AGENT_SESSION` or
  a variable Claude Code sets for each session (`CLAUDE_CODE_SESSION_ID`, `CLAUDE_PID`...), not only `CLAUDECODE`
  (`brain.gestures.agent_session`, `brain.detail.refused`); a configuration variable such as `CLAUDE_CODE_USE_BEDROCK`
  in the owner's terminal is none.
- The software pack extracted from the core (`wi-brain-software-pack`, TYPO-1): a project's `repos`, `audit`,
  `code_index` and `production` may be grouped under `software:` (the top level stays an alias; a key in both places is
  an error, an unknown key under `software:` a note in read mode), read alike by every command and guard; `brain audit`
  takes a project's root as a code repo by default, and the scout runs, only when the software pack applies to its
  kinds (none declared, one unknown, or one meeting the pack): a `strategy` or `creation` project is audited for no
  code repo, said in the report (`not_software` in `--json`), unless it declares `repos`
  ([docs/typologies.md](docs/typologies.md#the-software-pack)).
- **Session records say where a session ran** (`wi-brain-sr-provenance-fields`, `brain.provenance`): an SR gains
  `provider` (anthropic, bedrock, vertex, foundry...), `harness` (the tool that ran the session; it takes over `tool`,
  still written and read as its fallback) and `account` with its `plan`, written by the Stop hook, `brain record sr`
  and `brain record backfill`. The Stop hook takes the provider from the session's environment
  (`CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY`), else the account's, else the
  model's id; the account is the config.json `usage.accounts` entry in force, or the alias `BRAIN_ACCOUNT` names in
  the session's environment (two accounts on one machine, a switch within a day), never an e-mail address nor an
  account id (the hook ignores such a value and says so in `errors.log` without it; the SR schema refuses it).
  `brain record sr` and backfill take what the session's snapshot captured; a record backfill rebuilds keeps the
  values it had. `brain usage` and `brain status` read them first, and still compute them
  for a record without them. The SR schema moves (four optional fields under `v` 1): the release is a minor.
- Typology packs (`wi-brain-typology-packs`, spec-brain-typology-packs E3, TYPO-1, TYPO-4): a pack of
  `source/packs.yaml` names its `typologies` and bundles what a kind of project adds to the core (`layers`,
  `standards`, `stages`, `done`, `doors`, `roles`, `guards`, `registry`), each part's shape checked by `brain check`
  and an id this engine does not know a note in read mode; the engine ships the `software` and `research` packs
  (`typology_packs.yaml`), taken by a brain with `from: engine` (its own keys laid over the engine's); the clauses of
  done moved from the catalog into these packs (an item's clauses unchanged); `brain typologies packs` lists them and
  `brain typologies propose PROJECT [--apply]` plans the packs a project's `lifecycle.typologies` meet (the layers its
  store lacks, the standards it does not opt in to) and writes only the packs.yaml steps, nothing turned on silently
  ([docs/typologies.md](docs/typologies.md#typology-packs)).

### Fixes

- `test_vault`'s hang test no longer flakes on a loaded Windows runner: its gpg child runs in a job object of its own
  (created suspended, put in the job, then resumed; `tests/proc_tree.py`), killed with every process it started in
  one call, and anything it left (an agent the vault did not stop) ends when the job closes. `taskkill /T` killed the
  tree leaf first from one snapshot, so the child, between its fake gpg's death and its own, started the next gpg
  call, which survived. The test checks every fake it started, by a file each holds open on Windows, not by a pid
  Windows can reuse within seconds; `test_proc_tree.py` kills a parent that restarts its child at once.
- Two tests no longer flake on a slow Windows runner: `test_filelock`'s heartbeat test reads a virtual clock (a
  lock's `expires` is cut to the second, so two renewals within one second were equal) and treats a read during a
  replace as no renewal; `test_vault`'s hang test starts its deadline once the fake gpg is up, so the tree kill never
  falls while the tree's last process is being created.
- `brain bundle apply` recreates a running component whose mounted configuration changed (`wi-brain-bundle-config-restart`):
  each service of the rendered compose file is labelled with the hash of the bundle files it mounts
  (`brain.config-hash`), so `docker compose up -d` recreates the collector on a new `otelcol.yaml` (its
  private-attribute processors took effect only after a down and up); the plan says « recreated: its mounted
  configuration changed ». The first apply after this upgrade recreates each service that mounts a file, once.
  docs/mcp.md gives the owner's purge of what was written before (or the 31 days' wait).
- The cockpit's tests run in the CI again: its jobs install the `tui` extra (Textual 8, psutil), without which every
  `tests/test_tui*.py` was skipped, so `brain audit` measured the cockpit's modules at 0 % and three tests broke
  unseen when the frontier gained the score sort and the Size, Value and Score columns; they now expect both.
  `tests/test_ci_workflows.py` fails if a job that runs the suite stops installing Textual
  (`wi-brain-engine-debt`, batch 2).
- A machine whose OS install id cannot be read (no machine-id file) no longer keeps its `no-anchor` identity doubt
  forever, holding the memory export: the owner confirms that home with `"<name>": {"local_id": "..."}` under
  config.json `hosts` (the `local_id` of its `machine.json`, which the doubt prints; new optional key `local_id` in the
  config schema), bound to that one home, so a config.json shared by every machine vouches for no other machine that
  takes the name. An unreadable id is never a false `moved` any more (nothing to compare), and a home first seen with
  an anchor, or a name declared with one, stays a doubt. An MSYS or Cygwin Python reads `MachineGuid` through
  `/proc/registry` and gives the native Python's anchor. `brain doctor` says when a machine runs confirmed without an
  anchor (`wi-brain-machine-no-anchor-doubt`).
- `release_check.py --store` and `brain wave check X.Y.Z` name the wave a version PR closes, and how when it ships
  under another number (`wave-s3 (1.0.2, closed as 1.1.0, a jump)`), and find it when a wave was reached without
  `props.shipped_as` (by hand, or by an engine up to 0.5.0): the last tag tells it (`release_check.py` knows it,
  `brain wave check X.Y.Z --tag vP` from the brain): the wave labelled the tag's release shipped as itself, the one
  reached after it ships as this version and is the one checked. When the tag does not tell and that wave could have
  shipped as this version (the next minor or major after what it counts from), the version PR is refused instead of
  passing unread or checking the next wave as a jump; `brain item set <wave> props.shipped_as=X.Y.Z` records it
  (`wi-brain-release-check-shipped-wave`).
- The test suite no longer waits forever on a real gpg call: `test_vault` runs each key generation in a child
  Python process, bounded (120 s for the test's key generations together); on the deadline it kills that
  process as a tree (gpg and its agent: `taskkill /T` on Windows, its process group on POSIX), stops the agents of
  the gpg homes that appeared during the call and removes them, and skips the test with its reason;
  an error other than gpg's own surfaces as
  itself (`wi-brain-test-vault-gpg-hang`). `test_handover` no longer fails when pytest's temporary folder holds the
  pid it searches for, such as `pytest-4242`, its paths quoted for sh included (`wi-brain-test-handover-basetemp`).

### Changes

- **Optional, off by default**: nothing changes until the owner turns one on, by a PR of the brain once Upgrade step 1
  is done on every machine and in its CI (« Read by 0.6.0 only », below), or runs the command. Five refusals this
  release adds are behind optional config.json keys, each off by default, so that without them the engine refuses
  what 0.5.1 refused (docs/guards.md, README):
  - `config.json` `guards.gestures_session_markers: true` (default false): the acting gestures (`brain schedule
    install --apply`, `update`, `uninstall --apply`, `queue apply`, `handover root`, `tidy --remote --apply`, the
    cockpit's actions) refuse themselves while any agent marker is set (`brain.gestures.MARKER_NAMES`: `CLAUDECODE`,
    `CLAUDE_CODE_ENTRYPOINT`, `BRAIN_AGENT_SESSION` and the variables Claude Code sets for each session), and the
    command line's gate reads them too; off, the acting gestures read `CLAUDECODE` alone, the gate `CLAUDECODE`,
    `CLAUDE_CODE_ENTRYPOINT` and `BRAIN_AGENT_SESSION` (`wi-brain-schedule-guard-launchers`, « Added »).
  - `config.json` `projects.lifecycle_strict: true` (default false): `brain check` makes an unknown
    `lifecycle.stage`, `shape` or `profile` an error in strict mode (CI); off, a note only. Before turning it on, run
    `BRAIN_STRICT=1 brain check --all` with the key set and fix each value it names (`brain typologies` lists the
    stages; a standards stage written as `lifecycle.stage` is named with the stage it reads as, `mvp`: `build`)
    (`wi-brain-project-add-spheres`, « Added »).
  - `config.json` `projects.ids_strict: true` (default false): `brain project add` takes a name of 2 to 40
    characters only, never an alias another project or container holds; off, a kebab-case name from a letter of any
    length (a registered name, a container's id and the tree's root still refused, and so is a name another node
    holds as an alias: the entry would add an error to `brain check --all`, which refuses the write)
    (`wi-brain-project-ids-doctrine`, « Added »).
  - `config.json` `guards.gestures_wide: true` (default false): the owner guard matches the owner's gestures through
    words it cannot resolve and Python's inline code, and refuses a call that clears an agent session's markers; the
    MCP server now matches wide under the key only, off as 0.5.1 (`wi-brain-schedule-guard-launchers`, « Added »).
  - `config.json` `guards.refuse_token_read: true` (default false): the owner guard's check `token` refuses a
    session's Read, Grep, edit or shell call that reaches the machine's IPC token file, `brain render` registers the
    hook `tokenguard.sh`, and the MCP server runs the check under the key only; off, no check (its answers are still
    redacted) (`wi-brain-ipc-token-read-guard`, « Added »).
  - `config.json` `floor.acl: true` (default false; Windows, on a floor-only machine, `floor.only`): `brain floor lock
    --apply` also denies the account the sessions run as every write, delete, ACL or owner change of its Claude Code
    settings, hooks, skills, commands, agents and plugins and of the `.claude` folders of the brain's projects; its
    plan prints the elevated command line (`--account <SID>`), a step that stays the owner's, and `brain floor unlock
    --apply` lifts it (`wi-brain-floor-acl-lock`, « Added »).
  - `config.json` `floor.refuse` or `floor.only` (both default false, as before): the locked floor now watches only
    the variables that lift or redirect a guard, and `BRAIN_CONFIG` never lowers the floor it holds
    (`wi-brain-floor-watched-vars`, below).
  - `config.json` `usage.guard.memory_free_gb` (default 0: the memory percent, as before): the usage governor refuses
    a new session or workflow under that many GB of commit left, the percent then not read
    (`wi-brain-governor-memory-headroom`, « Added »).
  - `config.json` `hosts.<name>.local_id` (absent by default): the owner's confirmation of a machine whose OS install
    id cannot be read (`wi-brain-machine-no-anchor-doubt`, « Fixes »).
  - `config.json` `grades` (absent by default: the engine's labels): the access grades' labels
    (`wi-brain-access-doctrine`, « Added »).
  - `brain bundle apply` (the owner's run): the first one after this upgrade recreates each running service that
    mounts a bundle file, once; then only a service whose mounted configuration changed
    (`wi-brain-bundle-config-restart`, « Fixes »).
  - `brain public deny render --format gitleaks`: the deny list as a gitleaks configuration, a plan that never prints a
    term, then `--apply` (`wi-brain-deny-gitleaks-render`, « Added »).
  - `brain ship PR` and `brain ship --run`: the local merge queue, its new store `ship`; starting the merger as a
    service is left to the owner (« Added »).
  - `brain migrate --plan` and `--apply`: the engine's migrations of its own formats, its new store `migrate`; this
    release ships no step, so the plan has nothing to apply (`wi-brain-migrate`, « Added »).
  - The code index's second backend, codebase-memory-mcp: the owner installs its binary under
    `$BRAIN_HOME/code-index/cbm` (docs/code-index.md); without it every code index command reads GitNexus as before,
    and `brain index --backend cbm` says it is not installed (`wi-brain-code-index-adapter`, « Added »).
  - Typology packs: a pack of `source/packs.yaml` with `typologies` and its parts, or `from: engine` to take the
    engine's `software` and `research` packs; `brain typologies propose PROJECT --apply` writes only the packs.yaml
    steps. A project's `repos`, `audit`, `code_index` and `production` may be grouped under `software:`, the top level
    staying an alias (`wi-brain-typology-packs`, `wi-brain-software-pack`, « Added »; `wi-brain-research-pack`, in
    research-graph's CHANGELOG).
  - The project wizard: `brain project new` with `--lang`, `--tool SLOT=TOOL`, `--floor`, `--residency` and
    `--personal-data`, its packs and parts run by `--apply`; `brain project add` asks the qualification (`--profile`,
    `--kind`, `--stage`, `--floor`, `--team`, `--interactive`) and writes the entry's `lifecycle`; `brain init
    --examples` writes a person's default spheres (`scopes.yaml`: `pro`, `personal`, `academic`)
    (`wi-brain-project-wizard-tools`, `wi-brain-project-wizard-pack`, `wi-brain-project-add-spheres`, « Added »).
  - The canary's boot catch-up: a schedule entry `{command: vault canary --due 07:30, at: '07:30', at_logon: true}`,
    installed by the owner (`brain schedule install --apply`; `wi-brain-canary-boot-catchup`, docs/vault.md).
  - Project ids and access, the doctrines (docs; nothing is refused by access yet): `projects.yaml` `aliases`,
    `label` and `status` (a tombstone), a `scopes.yaml` container's `aliases`; `members.yaml` `groups` and the
    grants' `group`, `scope`, `grade`, `since` and `until`; `brain access explain` (`wi-brain-project-ids-doctrine`,
    `wi-brain-access-doctrine`, « Added »).
- **Read by 0.6.0 only**: an engine at 0.5.1 notes `config.json` `guards.gestures_session_markers`,
  `guards.gestures_wide`, `guards.refuse_token_read`, `projects` (`lifecycle_strict`, `ids_strict`), `floor.acl`,
  `usage.guard.memory_free_gb`, `hosts.<name>.local_id` and `grades`, `projects.yaml`'s `software:`, `aliases`,
  `label` and `status`, a `scopes.yaml` container's `aliases` and a typology pack's keys in `source/packs.yaml`
  (`typologies`, `layers`, `done`, `doors`, `roles`, `guards`, `registry`, `from`) in read mode and refuses them in
  strict mode (CI, `BRAIN_STRICT=1`). It renders a pack `from: engine` without the engine's parts, reads a tombstone
  as a live project, reports a grant to a group as a membership without a `person_id` (a warning, an error under
  `identity.require_signed`), reads a `decider` or `releaser` granted by `scope:` alone as the whole brain's (`brain
  check` warns: write `project:`), and its merge gate does not take a pin's `Keeps <alias>` (docs/formats.md). A
  brain sets one once every machine and its CI run 0.6.0.
- **What a brain gets by itself**, with no key: the session records' provenance (Upgrade step 4); `brain sessions
  self`; `brain coverage --from-ci`; the dirty main checkout alert (`checkout:<repo>`, at warn, in `brain alerts` and
  `brain status`); each decision pin's public alias; `brain audit` scouts a project's root as a code repo only when
  the software pack applies to its kinds (a `strategy` or `creation` project that declares no `repos` is audited for
  no code repo, said in the report) and reports a stale waiver, `waive.stale` (P2, never in the scout; ruleset 13);
  `brain decision answer --captured` records an answer on the branch that asked it; the cockpit's tests run in the
  engine's CI again; `brain.audit` split by concern, its public names unchanged.
- `brain decision answer --captured` records each answer where its DDR lives: one whose DDR only the asking
  session's branch holds (asked there, not merged yet) is written, refreshed, committed and pushed on that branch,
  carried by that branch's PR, instead of a fresh worktree from main where that DDR does not exist; one whose DDR the
  default branch holds keeps the PR from the default branch, judged on its copy (answered meanwhile, stale, a
  default); a mixed batch takes both in one run, with one result. A checkout with uncommitted changes is refused; a
  failure before the branch's commit puts the checkout back as it was; a failed push exits non-zero with git's
  message; `--dry-run` says where each answer would go (`wi-brain-captured-in-branch`).
- `brain.audit` is split by concern, its behaviour unchanged: the checks and their ruleset (`brain.audit_checks`),
  the measure of a project's repos (`brain.audit_measure`), the trend and the milestone (`brain.audit_trend`), the
  outputs (`brain.audit_render`); `brain.audit` keeps the backlog sync and the command, and every public name it had
  (`brain.audit.measure`, `CHECKS`, `RULESET`, ...: `__all__`, the same objects), so a plugin that imports them needs
  no change. A private helper (`_moved`, `_repo_tokens`, ...) is now its module's, and a patch must name the module
  that reads the name: `brain.audit_checks.PENDING` and `CALIBRATED`, `brain.audit_measure._repo_tokens`, and
  `brain.audit_measure.measure` for the trend's weeks (a patch of `brain.audit.measure` reaches `brain audit`'s own
  measure only) (`wi-brain-engine-debt`, batch 2).
- The locked floor watches only the variables that lift or redirect a guard (`wi-brain-floor-watched-vars`; under
  config.json `floor.refuse` or `floor.only`, both off by default): the `BRAIN_*` names stay watched as a class, but
  `BRAIN_STRICT` and the hints' switches pass, `BRAIN_NOW` and `BRAIN_FAULT` pass while the guard's home is the
  default one (the engine honours them on a scratch home only), and `BRAIN_CONFIG` and `BRAIN_PROJECTS` pass as one
  literal absolute path inside a worktree of the repository that holds config.json (`git worktree list`), in bash,
  `export`, `env` and PowerShell's `$env:` forms. `BRAIN_CONFIG` never lowers the floor the guard holds: the
  config.json found without it holds its floor too (`brain.config.anchored`), in Python and in `guard.sh`. The
  checkout that holds config.json pulls its upstream (`git pull`, `git pull origin refs/heads/main`), judged by what
  the pull brings: main or master of a remote that is no local path, read when the pull is judged; a `git remote`
  that writes is refused in every worktree of that repository. On Windows the watched names are read in any case
  (`brain_home=`), `HOME` and `PATH` included, and `NAME[0]=` is an assignment; `guard.sh`'s
  pre-filter now starts Python for every shape of a watched assignment, which it let through without one (`BRAIN_HOME=x claude`)
  (docs/guards.md, « The environment »).

## 0.5.1 — 2026-11-17 — Measures, the locked floor and the wave tooling

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then run the installer's `-Apply` instead. Until then
   the commands this release adds are not there (`brain release prepare` and `pin`, `brain wave close-merged` and
   `rename`, `brain notes`, `brain floor`, `brain lint formats`, `brain telemetry`, `brain rules diff`, `brain lot
   check`, `brain resources`) and none of its optional keys is read. Do it on every machine and in the brain's CI
   before a brain sets one of them: an engine at 0.5.0 does not know them (« Read by 0.5.1 only », under Changes).
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered. Until then a session keeps
   0.5.0's hooks: `guard.sh` runs under `bash` rather than `bash -p`, its pre-filter does not hand the guard every
   spelling of the owner's gestures (`brain --project P usage allow`, `brain vault ... reseal`, `brain queue apply`),
   and neither `guard.sh` nor `inject-rules.sh` reads `config.json` `floor`. The new hooks also skip a `BRAIN_PYTHON`
   whose file name holds no `python` (nor is `py` or `pypy*`) for the next candidate, `<BRAIN_HOME>/venv`'s, and the
   close-item skill appends `brain impact --diff --markdown` to the PR body.
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one until then. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`:
   each local checkout of `public.repos` in the registry); by hand, `brain check --public --history` in a checkout
   they skipped (uncommitted work, named in their output) or outside the registry, before its next push. From this
   release a push to a public repo that the guards let through also gets the private-text advice (« Added »): advice
   only, never a refusal.

Nothing to run for the rest: what this release could newly refuse is off until the owner turns it on, each behind an
optional key (« Optional, off by default », under Changes), save three refusals on by default (« On by default », under
Changes): `brain usage allow` without `--check` lifts the memory and session caps only, `brain wave add X.Y.Z` refuses
a release other than the computed one, and a `config.json` that cannot be read turns the locked floor on.

### Added

- `brain telemetry summary` and `brain telemetry status` (`wi-brain-otel-telemetry`): Claude Code's OpenTelemetry
  export as the sovereign collector stored it, read at zero token with the standard library (`brain.otel`, rotated
  files included). The summary gives, per UTC day, model and session, the tokens by type, the cost, the API requests,
  errors and retries, then the tool decisions by decision and source, the tools' failures and error classes and the
  hooks' p50 and p90 (`--days`, a rolling window, `--session`, `--top`, `--json`), and names any attribute key not
  reviewed yet. The status says whether the export is on, whether the collector's health endpoint answers (bounded,
  no redirect followed) and how old each signal's last record is: exit 1 when the export is on and the collector is
  down, or receives nothing while Claude Code writes transcripts; a quiet spell is a warning.
- `brain usage --kind all|skill|rule|command|script|mcp|tool|hook|guard|plugin|scheduled` (`wi-brain-rule-usage`):
  the usage counters of every kind of tooling, keyed by a stable tool id (`brain.toolids`: a Skill call, a slash
  command, a Read of the SKILL.md and an Agent's prompt naming it are one skill; a transcript's MCP tool and the
  OpenTelemetry export's are one). Per tool: calls, sessions, projects, the token cost that can be attributed, the
  last use; a skill, rule, brain command or schedule unused for 30 days is marked « retire or merge » against an
  inventory, an MCP tool, hook or plugin once seen and silent since. A brain command keeps only the registry's
  subcommand, never an argument. The transcripts stay the first source (the token ledger's scanner 4 adds each row's `tooling` and
  `refused`, so the rows are rescanned once); the export adds the hooks' runs and durations, the tools' durations and
  the rejected calls when the collector runs; the guards ledger names each refusal's guard, joined by tool use id.
  `--json` carries the replay of the sources against each other (`misses`). `brain perf --usage` reads brain
  commands through the same parser.
- `brain rules diff`, read only: the rule units of `~/.claude/CLAUDE.md`, the brain's global rules, the project's
  `CLAUDE.md` and the machine's feedback memory notes, classed identical, near (`brain lint rules`' measure), one
  side, and, with the owner's subject list (`config.json` `rules_diff.subjects`, a new optional key, or `--subjects`),
  contradictory (one subject and scope, two values, French or English) and to check; `--json`; the notes of
  `rules_diff.restricted` projects by name and subjects only, never in an agent session (README, « The rules across
  their sources »).
- A project's `schedules_owner: {file, apply, floors}` in the registry names where the tasks its own installer
  registers change: `brain schedule list` shows each found task's file and apply command, its floor when it is a
  collector, and `BELOW FLOOR` when its cadence is slower, it has none or it is disabled; a floored task missing from
  the scheduler is said under the list; `brain check --all` checks the key (SCHED-1, `wi-brain-schedule-settings`).
- `brain wave close-merged X.Y.Z [--repo NAME]... [--repo-dir D]... [--since REF] [--until REF] [--write] [--json]`
  (`wi-brain-close-from-fragments`, `brain.closemerged`): the items a wave's merged PRs deliver, closed from the PRs
  themselves. In each repo of the project, the PRs merged on the default branch since the last release tag before
  X.Y.Z (git alone: GitHub's merge and squash commits), each mapped to its items by the changelog fragment it added
  (`changes/` or `packages/<name>/changes/`: `<item>.md`, `<item>-<section>.md`) or an item id in its title, a revert
  taking its PR out; the plan closes each open one done with `--pr "<repo> #N"`, the PR's title as the outcome and its
  merge's date, and `--write` writes it (refused while a repo could not be read). It lists the items already closed,
  the PRs and fragments that name no item and the wave's open items no merged PR names.
- An item closed with `--evidence` shows it where a PR is shown: the cockpit's item detail, the digest's closed items, the items a lesson led to and `research_graph closed`; `brain item close` prints the journal's line with the PR or the evidence (`wi-brain-evidence-views`).
- A virtual clock and injected faults (`brain.faults`, `wi-brain-fault-injection`): `BRAIN_NOW` (a frozen point,
  `2030-01-31T22:00:00Z`, or a shift of the real clock, `+3d`) is the engine's « now » in the shared helpers
  (`brain.stateio`'s stamps and log months, `brain.net`'s breaker windows, `brain quiet`, the modules' `_now`
  helpers); `BRAIN_FAULT=<point>[@<glob>]:<kind>` injects `write:disk-full`, `write:killed` (exit 137 before the
  move), `read:corrupt` (the bytes on disk unchanged) and `net:timeout` or `net:refused`, so the command line and the suite
  play a failure end to end, on a scratch home only (`BRAIN_HOME` another folder than `~/.brain`: on the real one a
  command refuses to run and a helper ignores them). A value the engine cannot read makes a command, a plugin's
  included, refuse to run (exit 2). `brain quiet` writes its state atomically and says a write it could not make
  (exit 1) instead of a traceback.
- Format lints (`brain.formatlint`, `wi-brain-format-lint`): three rules, a path into the brain's home built outside
  `brain.paths`, a file of the home written around `brain.stateio`, a test reading the real home, read by two
  backends the owner switches on in `config.json`, both off by default (new optional keys
  `audit.format_lints_python`, `audit.format_lints_ast_grep`): the python one in the AST, the ast-grep one as YAML
  rules (`brain/lints/*.yml`) run by the `ast-grep` binary at its pinned version, 0.51.0 (N/A without it; the owner's
  install, the new `lint` extra). Switched on, `brain audit --diff` says what a change adds (info) and defers what a
  touched file had, never blocking. `brain lint formats [--backend B | --compare] [--json]` runs them over a repo
  and compares the backends (the occurrences each finds that the other does not, and their times).
- A read gate on `$BRAIN_HOME` (`wi-brain-home-read-gate`): `brain.classes.home_store(store, exit)` resolves a store
  and an exit to its path or refuses (`classes.Refused`: a secret store whatever the exit, a store `decide` says never
  or sealed for), `classes.home_files(exit)` is the only walk of `$BRAIN_HOME` (it never enters a secret store nor
  follows a link), `classes.home_sizes(until)` sizes it by top name under a deadline tested on every entry, and
  `classes.home_names()` lists its top names. The machine probe's size of `$BRAIN_HOME`, the stores section of
  `brain resources` (a secret store has no row; the entries a spent budget left out are named, `left_out`) and the
  uninstaller go through it, and `tests/test_classes_home.py` fails on any other walk of `$BRAIN_HOME` in the engine's
  code (docs/vault.md, « The read gate »). The probe's `brain_home.bytes` no longer counts the secret stores.
- `brain impact` where the work happens (`wi-brain-impact-surfaces`): `--markdown` prints the checklist as a PR
  body's section (`### Impact (brain impact --diff)`, each entry a task, every text escaped for GitHub's Markdown);
  the cockpit's Health tab gains an Impact view, `brain impact --diff` of the branch of the checkout it runs from,
  read at each probe; a project's new optional `overlays:` key (another repo's graph store read with its first one,
  read-only, research_graph's `--overlay` format) is walked by `brain impact`, and the code map places the overlay's
  CodeRefs (from a worktree too: the overlays are resolved beside the main checkout). An overlay that cannot be read
  is left out whole and named. An engine before this one reads `overlays:` as an unknown key: a note in read mode,
  an error under `BRAIN_STRICT` (CI): pin this engine before a registry declares one. The engine's close-item
  procedure appends `brain impact --diff --markdown` to the PR body before the PR.
- The lite suite (`wi-brain-lite-suite`, marker `lite`: `pytest packages/brain -m lite`): the stranger test's Lite
  scenario run on the checkout's engine (checked) with `docker`, `podman` and `gh` replaced by shims that leave a
  mark, the proxies pointed at a listener that counts connections, no `BRAIN_GRAPH_PYTHON` and `brain refresh
  --offline`; then an ADR, the records' check, a sync, the capture hook. What each step wrote is read back (journal,
  decision log, item, DDR, the views regenerated, the derived links, the session event), with no mark and no
  connection: the core keeps its guards, records, decision queue, backlog, journal, ADRs, rule injection, capture
  and views. In the CI a missing `brain` launcher fails it rather than skipping it.
- `brain lot check [SESSION] [--branch B]... [--keep B]... [--repo-dir D]... [--scratch GLOB]... [--lot NAME]
  [--offline] [--json]` (`wi-brain-lot-close-check`, `brain.lotcheck`): whether a finished lot's session can be
  archived, read only: from the desktop app's file of the session, each worktree on its branches clean, each branch
  merged (its PR, or the default branch holds it) or kept on purpose, and pushed; « ready to archive » with what to
  remove (worktrees, branches, scratch folders), else what is left. The archive itself stays the app's tool.
- `brain merge-ready PR --with PR... [--test] [--python P]` (`wi-brain-merge-ready-together`, `brain.mergetogether`):
  PRs green alone checked as they will be merged, together. Each passes the gate alone; then the heads are merged on
  the base in the order given by `git merge-tree` with the repo's merge driver (nothing checked out), a head that
  conflicts with one before it left out with its files; the same merges made as plain text say which PR GitHub will
  see conflicting once those before it merge (a new head needed: merge the base into it locally, push; not ready, no
  stamp for it). The tests `brain impact` chooses for the set are listed, and `--test` runs them in a scratch
  worktree of the integrated commit. Each head ready as it is gets its stamp, naming the PRs it was checked with and
  the merge order (`together`); exit 0 when the whole set is ready.
- `brain notes init DIR [--from VAULT] [--apply]`, `brain notes check` and `brain notes find WORDS`: the owner's notes home, Markdown with wikilinks in a private repo of its own, laid out by plan (lifecycle and class folders, a template per note type, the `.gitignore` of the confidential and sealed folders), checked against the new `notes.schema.json` (ids, Brain links, secrets, contact data, classes) and searched by SQLite FTS5 with zero token; found through the new optional `config.json` `knowledge` key or a `projects.yaml` entry with `kind: knowledge`, never loaded as a project (`wi-brain-notes-home`).
- The owner's gestures declared once (`brain.gestures`, `wi-brain-owner-only-registry`): every command or flag only
  the owner runs (`brain usage allow`, `brain handover root`, `brain schedule install --apply`, `brain ipc
  otel-headers`, `brain vault open`, `drill`, `device init`, `device forget-previous`, `reseal --apply`, `brain
  update`, `brain uninstall --apply`, `brain queue apply`, `install.ps1 -Apply`) is one list that the owner guard and
  the command line read; a test checks that each is refused to an agent's session, by the guard, guard.sh's
  pre-filter and the command line, and listed in docs/guards.md. The guard finds a gesture however brain is run
  (`python -X utf8 -m brain`, `-mbrain`, `-Imbrain`, `uv run brain`, brain's options or their prefixes first, options
  between its words, a flag's prefix), where `brain usage allow` and `schedule install --apply` escaped it before. The
  new optional config.json key `guards.owner_strict` (default false) adds the refusals this release brings to what
  passed before: at the guard, `brain vault reseal --apply` and the gestures whose commands refuse themselves already
  (`vault open`, `drill`, `device init` and `forget-previous`, `update`, `uninstall --apply`, `queue apply`); at the
  command line, exit 2, `brain usage allow`, `brain schedule install --apply` and `brain vault reseal --apply` in an
  agent's session.
- The push guard's private-text advice (`wi-brain-private-text-prepush`): a `git push` to a public repo that the
  guards let through gets, in the session's context, the passages of 8 words or more that the lines its commits add
  (those the remote has not) share with the owner's rules and notes on this machine, by file, line and source, never
  their text: reworded in their PR rather than before the tag, where `brain check --public --private-text` refuses
  them. Nothing is refused; the ledger records the advice as `public:private-text`, a scan that fails lets the push go
  (`errors.log`), and `BRAIN_GUARD_ALLOW=public:private-text` turns it off. The windows are hashed and cached in
  `<BRAIN_HOME>/cache/private-text.json` (never the words), and one push reads 500 commits at most.
- `brain project add` writes the new project's map in the notes home, `maps/NAME.md` (`type: map`, `scope: [NAME]`), by plan then `--apply`, never over a file; `--no-notes` leaves it out, and without a notes home the plan says why there is none (`wi-brain-project-add-notes`).
- `brain release pin vX.Y.Z [--planning ROOT] [--write] [--json]`: the planning brain's pin PR in one command, run in
  a branch of that brain: `engine.pin` moved in `config.json` with the engine stores its `classes:` block misses, the
  adapter plugin's shim `PIN` line, the tag's Upgrade steps since the pin that name `config.json` listed, and the
  brain's open PRs that name the version; a plan, then `--write`, refused on its default branch
  (`wi-brain-release-pin`; docs/release.md, « 4. The pin and the machines »).
- `brain release prepare X.Y.Z --theme T`: the version PR's mechanical part in one command, a plan then `--write` in
  order, stopping at the first step that fails: both `__version__`, the research-graph pin, `brain_version`, the
  install lines and the stranger test's `--ref` (only the lines that name the previous version); `freeze_store.py vP`
  (skipped once frozen); `changelog.py compile`; `FEATURES.md` and `docs/reference/` rendered from the planning brain
  (with `--force`: the release's engine is ahead of that brain's pin until its pin PR, which its `views.strict` would
  refuse); `release_check.py --store`, then its `--preview`. It names what stays a model's: the Upgrade steps' prose, the pilot
  page's line and the review (`wi-brain-release-prepare`).
- `brain resources [--by machine|project|session|container|store] [--quick] [--json]`: what runs for the Brain costs
  this machine, at zero token (`brain.resources`, one sampler): the CPU, the committed memory, the free space of the
  Brain's drives and the temporary folder, the network's throughput up and down; each Claude Code CLI's memory and
  process tree tied to its session (its command line, else its folder in the desktop app's sessions), with its tokens
  today; the brain commands and the test suites running; the containers (`docker stats --no-stream`, bounded; Docker
  absent, down, slow or answering garbage is a state) and the stack that declares each; the stores' sizes under
  BRAIN_HOME, the transcripts and Temp; the tokens today, the quota's pace and the room left in session-hours; WARN at
  85 %, CRITICAL at 95 %. The cockpit's header carries the same sampler's band at its right (CPU, RAM, disk, network,
  tokens today, quota and pace), read by a worker every 3 s without starting a program; a click on it or `9` opens
  the detail until the resources tab comes. psutil joins the `tui` extra for the process rows; without it the
  machine's totals come from the standard library. The test suite's `-n auto` keeps one worker per CPU thread with
  psutil installed (xdist would count physical cores) unless `BRAIN_TEST_WORKERS` or
  `PYTEST_XDIST_AUTO_NUM_WORKERS` says otherwise (`wi-brain-resources-view`).
- One view of every scheduled task of every project: `brain schedule list` adds the tasks found under each project's
  `alerts: scheduler:` folders to the declared schedules, each with its cadence, window (hidden or visible), enabled,
  its project's quiet hours, a collector's floor, its last run, the file its value lives in and how it changes; the
  cockpit's Settings tab gains a Schedules page. `brain schedule set NAME` changes a declared schedule in the file that
  declares it, as a plan then `--apply`, comments kept; nothing is installed until `brain schedule install --apply`.
  A schedule entry gains `visible` (a console window; hidden stays the default) and `floor` (a collector's slowest
  cadence: a slower `every` and a `--disable` are refused); an engine before 0.5.1 refuses these two keys, so a
  registry declares them once every machine runs 0.5.1 (`wi-brain-schedule-settings`).
- **Where a session ran** (`wi-brain-session-provenance`, `brain.provenance`): `brain usage` adds a « where » line and
  `--by provider|harness|account` (`--json`: `sources`), and `brain status` the same breakdown in its tokens row
  (`tokens.sources`), computed when the report is built: the model's provider (anthropic, bedrock, vertex,
  foundry...: the account's, else the model's id), the harness (the session record's `tool`) and the account with its
  plan, an alias the owner sets in config.json `usage.accounts` (by `since`, a UTC day, and by harness), never an
  e-mail address nor an account id (config.json's schema refuses one).
  Old ledger rows read alike, from their model and day. `usage.accounts` is an optional key, which an older engine
  reads with a note and refuses in strict mode (CI, `BRAIN_STRICT=1`): set it once every machine and the brain's CI run
  this engine. The session record is unchanged: its provenance fields come with `wi-brain-sr-provenance-fields`.
- The locked floor (`wi-brain-unadopted-floor`, `brain.floor`): a line of the owner's rules marked `<!-- lock -->`
  (or `<!-- lock: ID -->`) is locked, and the guard's new `floor` refusals hold the floor: a session's `git push` to
  `main` or `master` (check `main`, read as git reads it: `@`, `:`, wildcards, `push.default`, `remote.<name>.push`,
  `git -c`), a forced push (check `force`, long-option prefixes included) and a write of the config.json the guard
  reads, of its pointer or of a variable that chooses it (check `config`), under the new optional config.json key
  `floor.refuse: true` (default false). `floor.only: true` makes a machine floor-only until it is adopted: only the
  locked rules are injected, only the floor's refusals, the secrets and the configuration checks and the owner
  guard's override category run (no session lifts its own floor), and the memory notes are not synced either way.
  `BRAIN_GUARD_ALLOW=floor` lifts the refusals, the owner's.
- While the floor is on (`brain.floorguard`, docs/guards.md): git configuration from the command line or the
  environment, aliases that cannot be read, a write of git's configuration and any git command but reads in the
  checkout that holds config.json are refused; so are what stops the guards for later sessions (`BRAIN_PYTHON`,
  `CLAUDE_CONFIG_DIR`, `disableAllHooks`, the core plugin turned off, `HOME`, `USERPROFILE` or `PATH` set, the venv
  removed), whatever spells the name or the path; a guard error refuses the call, and `guard.sh` refuses every call
  it cannot judge rather than run PATH's Python. Each check reads what a wrapper or a nested shell runs; git's
  global options are an allowlist; every assignment form of git's, the shell's, the Brain's and Claude Code's
  variables, a copy or an extraction onto what the floor keeps, a write of the registry's Environment key and the
  plugin that runs the guard are refused; an edit is judged on the file it leaves. `hooks.json` runs `guard.sh`
  under `bash -p`.
- `brain floor lock` holds the floor by the operating system (`brain.floorlock`, `brain.floorhook`): its plan prints
  the floor it locks and one command line to run from Win+R with Ctrl+Shift+Enter (no shell: an absolute
  interpreter, `-I`, `--wait`; `brain floor unlock` prints its own); `--apply` (elevated only; `--lower` to lower a
  locked floor) installs a new copy of the guard as a system component under `<Program Files>/Brain/guard` (an
  interpreter compiled in place, its code, the plugin's hook scripts, a manifest of hashes with the bytecode), never
  removing the copy its own interpreter runs from, writes Claude Code's managed settings
  (`managed-settings.d/brain-floor.json`: `allowManagedHooksOnly`, so no user, project or plugin hook rewrites a call
  after the guard; the plugin's hooks declared from the copy in exec form, the guard and the governor with
  `onFailure: block`, Claude Code v2.1.295 or later, and a deadline that refuses), checks every file, puts the managed
  file and the lock file back together when a step fails, then writes the lock file (`<ProgramData>/Brain/floor-lock.json`, `/etc/brain`), whose copy of
  the floor is the authority (config.json is only compared to it). Nothing in the user's profile is locked: the
  personal brain's worktrees keep working. Under a lock the guard ignores `BRAIN_GUARD_ALLOW`'s floor names and the
  environment's `BRAIN_HOME`, `BRAIN_PYTHON`, `CLAUDE_PLUGIN_ROOT`; `brain floor unlock --apply` removes all three;
  `brain floor status` walks every file. Under `floor.only`, or wherever a lock exists, the guard refuses every call
  while the lock does not hold (`brain.floor.unlocked`: the session token's effective access, the manifest's hash,
  config.json's floor). While the floor is on, a path piped into a cmdlet that writes and a .NET method that writes
  (`.MoveTo(`, `.CopyTo(`, `.Replace(`, `.Delete(`) are read, and a settings file changes by Write or Edit only (git, an archive or a link that
  would write one is refused), the interpreter's base installation and Python's startup files are kept, git options
  and configuration keys that write or run are refused (an ordinary repo's keys pass), functions of any body, aliases
  and every assignment form are read, and the shell's reserved words are read through (`time -p`, `coproc`). An
  edit that adds a settings file's PreToolUse or PermissionRequest hook, or an env key that picks a shell or git
  (`CLAUDE_CODE_GIT_BASH_PATH`, `CLAUDE_CODE_SHELL*`, `SHELL`, `GIT_EXEC_PATH`, `ComSpec`, `PATHEXT`...), is refused;
  a static member called through a .NET type held in a variable (`$t = [type]'IO.File'; $t::...`) and `Set-Content`
  on the `function:` and `alias:` drives are refused; a network path is judged as written, never resolved; the guard
  runs git by the path the lock names, never from the working directory. While the floor is on, a settings write adds
  only the `env` names of `brain.floor.ENV_ALLOWED` (each with its reason; `BASH_FUNC_*`, `GIT_*` and the rest are
  refused), a write that adds `hooks:` to a skill's, command's or agent's frontmatter is refused, a .NET member reached
  through anything but a literal `[Type]` is refused, and `\\?\` and `\\.\` paths but a drive letter's are judged as
  written. A settings write also adds or changes only the top-level keys of `brain.floor.SETTINGS_ALLOWED` (the
  command-line keys such as `apiKeyHelper`, `otelHeadersHelper` and `statusLine` refused), its path is read with its
  NTFS stream dropped (a write to a stream is refused), frontmatter is read as YAML, and `git apply`/`git am` from
  standard input are refused. A write is judged by the file it reaches (a hard link by its identity), and
  `claude plugin install|enable|update|marketplace add|update` are refused under `floor.only` too. Four classes are
  refused as classes, not spellings (`brain.floorpwsh`): a link in any spelling, tool or interpreter whose paths reach
  what the floor keeps, a `.claude` or `.git` folder, or that the floor cannot resolve, and a call that makes a link
  and writes (inline code read by a positive rule after NFKC normalisation; cmd's carets removed; awk and sed that
  run a command, PowerShell script blocks run from text refused); any write, copy, merge or extraction into a `.git`
  folder by anything but git, and git's own writers aimed into one; `git am`, `rebase`, `cherry-pick` and `revert`
  resuming a queue (`--continue`, `--skip`, any prefix), `git apply` unless its options, read as git reads them, are
  read-only, and `git clone`/`init` given a template or configuration; a glob or a brace read as the shell expands
  it, and a path the floor cannot resolve refused where its text may reach what it keeps. The managed settings also
  set `strictPluginOnlyCustomization: ["hooks", "mcp"]` and `strictKnownMarketplaces` (the brain's marketplace only);
  the guard's copy carries the rendered rules and hook contract, and on Windows its hooks run the copy's own engine.
- Under a lock, the guard's refusal names the elevated `brain floor lock --lower` and `brain floor unlock` instead of
  `BRAIN_GUARD_ALLOW`, and `guard.sh` no longer steps aside for the managed file (it judges where the managed
  settings are not in force: Claude Code's managed sources are first-wins).
- The owner guard reads the override's name as the shell and JSON read it (quotes, carets, escapes) and resolves
  a path before comparing it (an NTFS stream's name, a junction); under `guards.owner_strict` it also refuses
  `BRAIN_PYTHON`, `PYTEST_CURRENT_TEST`, `CLAUDE_CONFIG_DIR` and `disableAllHooks` set for later sessions.
  `guard.sh` runs no `BRAIN_PYTHON` whose file name holds no python.
- The wave quota gate (`wi-brain-wave-quota-gate`), off by default: with config.json
  `usage.guard.wave_quota: {"ask_over_pct": 90, "max_streams": 3}`, the usage governor refuses a `start_session` that
  starts a session now when its master already has `max_streams` live streams (its running or starting children in the
  desktop app, and for a minute the starts no child matches yet), and asks the owner when the week's forecast at its reset
  (`brain usage quota`'s pace) plus the stream's estimate (its brief's `usd=`, else the median session's) goes over
  `ask_over_pct`. A forecast or a session tree it cannot read, or a count past 2 s, lets the start through with a note.
  `brain brief`, `brain wave plan`, `brain next` and `brain usage guard` say how many streams fit now, and a wave
  plan's round holds at most `max_streams` lots. `brain usage allow --check streams` (or `wave_quota`) lifts
  either check; an allow without `--check` leaves the gate on.
- `brain next` and `brain wave check X.Y.Z` say the release the wave will be: the patch it is named for or a minor,
  the first merged PR that tipped it and the reasons (a schema that moved, an Upgrade step beyond the standard ones),
  from the release preview of the engine checkout's `origin/main`, so the version and the wave's name are decided
  before the version PR. `release_check.py --preview` gains `--ref REF` (preview a commit, the working tree left
  alone) and `--json`. Advisory: no exit code changes (wi-brain-wave-version-forecast).
- A Local services step in the setup wizards, for any owner: the cockpit's Setup page gains six optional steps in
  their order (the machine's token, Claude Code's OTLP export and its `otelHeadersHelper` shown as the exact settings
  lines, the collector requiring the token by a PR, the sovereign bundle, `brain health ipc`, Cursor's MCP server
  rendered), each a logged brain command, the owner's own steps kept as plans; `brain init` prints them among its next
  steps. `brain ipc token --plan` says what `--init` would do and exits 0 (`wi-brain-wizard-local-services`).

### Fixes

- `brain memory sync` counts its two weeks of kept branches from the run's day, not the wall clock, so a run dated in the past keeps its own branches, and a `day` that is no ISO date is refused before anything is pushed.
- The sovereign collector no longer stores the account with every record (`wi-brain-otel-telemetry`; the owner's
  decisions ST-7 and ST-8): its processors drop `user.email`, `user.account_uuid`, `user.account_id` and
  `process.owner` from the records' attributes and their resource, and a tool's parameters and a failure's error text
  (its class, `error_type`, stays), in every pipeline; an MCP or a skill call keeps its names. A running collector
  takes the new configuration once `brain bundle apply sovereign` has written it and `brain down otel-collector`,
  `brain up otel-collector` have restarted it; `brain telemetry` drops the same attributes from the files written
  before.
- A first `install.ps1 -Apply` installs the profile's extras: `brain profile` (and `render`, `set`, `list`, `show`)
  runs with no personal brain and no graph store above the folder, on the machine's profile and the built-in base,
  where it stopped on the missing root; so the installer, which reads `brain profile render` right after its pip
  install, never added the default profile's `tui` before a `brain init`. A render that still fails says how to add
  it (`-Apply -Extras tui`) (`wi-brain-install-profile-extras`).
- The memory sync no longer overwrites anyone's work (`wi-brain-memory-sync-safety`): a same-name note with no base is
  a conflict copy, never a replacement of `main`'s; `MEMORY.md` is never unioned nor regenerated (a divergence is a
  conflict copy, like any note); a note with a secret stays on its machine alone while the others export; a key no
  registered project, `main` or `BRAIN_MEMORY_MAP` claims is not exported, and its changes start no SessionEnd run. The
  push uses `--force-with-lease` on the machine's last push: a branch someone else pushed to is left as it is and the
  notes go to `<branch>-2`, with an alert. A PR body someone edited, or a reviewed PR, gets a comment instead of an
  edit; an older PR is closed as superseded only while its head is the machine's own push. Backups are named by their
  content's hash and never overwritten, and the new `brain memory undo KEY/NAME.md` puts back the copy an import
  replaced only while the note still holds what was imported (else it writes `<name>.undo-conflict` beside it).
- `brain tidy --apply` deletes a merged local branch by compare-and-delete once origin's default branch (or the local one) holds its tip, instead of `git branch -d`, which refused every branch merged since the clone's own main last moved; a branch that moved after the plan is kept (`wi-brain-tidy-branch-delete`).

### Changes

- **Optional, off by default**: nothing changes until the owner turns one on, by a PR of the brain once Upgrade step 1
  is done on every machine and in its CI (« Read by 0.5.1 only », below).
  - `config.json` `guards.owner_strict: true`: the owner guard also refuses the gestures `brain.gestures` marks strict,
    at the guard `brain vault reseal --apply`, `vault open`, `drill`, `device init` and `forget-previous`, `brain
    update`, `uninstall --apply` and `queue apply`, at the command line (exit 2, in an agent's session) `brain usage
    allow`, `brain schedule install --apply` and `brain vault reseal --apply`, and `BRAIN_PYTHON`,
    `PYTEST_CURRENT_TEST`, `CLAUDE_CONFIG_DIR` or `disableAllHooks` set for later sessions (docs/guards.md, the owner's
    gestures). Without it the guard refuses what 0.5.0 refused, however brain is spelled.
  - `config.json` `floor.refuse: true`: the locked floor's refusals (a session's push to `main` or `master`, a forced
    push, a write of the config.json the guard reads), and while the floor is on the guard refuses what it cannot
    judge; `floor.only: true` makes a machine floor-only until it is adopted (the locked rules alone, the floor's
    refusals, the secrets and configuration checks, no memory sync). `brain floor lock` then holds the floor by the
    operating system: its plan prints one command line, and `--apply` runs elevated only, a step that stays the
    owner's (`brain floor unlock` prints its own).
  - `config.json` `rules_diff.subjects` (and `rules_diff.restricted`): `brain rules diff` also classes rules as
    contradictory or to check on the owner's subject list; without it, identical, near and one side only.
  - The notes home: `brain notes init DIR` (a plan, then `--apply`), found through `config.json` `knowledge` or a
    `projects.yaml` entry with `kind: knowledge`. Its search index is a new engine store, `notes-index`
    (`$BRAIN_HOME/notes-index`, derived): a brain that does not declare it gives it its suggested class, sealed, and
    `brain check --all` notes it without failing; `brain classes --suggest` gives its `classes.stores` line, and
    `brain release pin` adds it with the pin.
  - `config.json` `audit.format_lints_python` and `audit.format_lints_ast_grep`: the format lints in `brain audit
    --diff` (info and deferred lines, never blocking); the ast-grep backend needs the `ast-grep` binary at its pinned
    0.51.0, the owner's install (the `lint` extra), and is N/A without it.
  - `config.json` `usage.guard.wave_quota` (`ask_over_pct`, `max_streams`): the wave quota gate of the usage governor.
  - `config.json` `usage.accounts`: the account aliases `brain usage --by account` shows.
  - `projects.yaml` `schedules_owner` (`file`, `apply`, `floors`): the tasks a project's own installer registers, in
    `brain schedule list` and checked by `brain check --all`; a schedule entry's `visible` and `floor`.
  - `projects.yaml` `overlays:`: another repo's graph store read with the project's, by `brain impact` and the code
    map.
  - The `.gitattributes` lines `brain merge-driver install` lists (`--json`: `missing`): the reference's pages merged
    as views; without them git merges those pages as text, as before.
- **Read by 0.5.1 only**: an engine at 0.5.0 notes `config.json` `guards`, `floor`, `rules_diff`, `knowledge`,
  `audit.format_lints_*`, `usage.guard.wave_quota` and `usage.accounts`, and `projects.yaml` `overlays:`,
  `schedules_owner` and an entry's `kind` (the notes home's `kind: knowledge`, which it would also read as an
  ordinary project), in read mode and refuses them in strict mode (CI, `BRAIN_STRICT=1`); it refuses a schedule
  entry's `visible` and `floor` in every mode. A brain sets one once every machine and its CI run 0.5.1.
- **On by default**, with no key: what 0.5.0 let through and this release refuses.
  - `brain usage allow` without `--check` lifts the memory and session caps only (`memory`, `sessions`,
    `brainstorms`), where 0.5.0's lifted the whole usage governor: a `start_session` refused at the quota's critical
    or warn threshold needs `brain usage allow --check critical` (or `--check warn`), which its refusal names, and no
    allow lifts a stale quota reading any more (one `get_usage` call reads it again; `BRAIN_GUARD_ALLOW=usage` still
    lifts it). `BRAIN_GUARD_ALLOW=usage:CHECK` lifts that check only, where any `usage:` name lifted every check: an
    environment that relied on it sets `usage` instead. An `allow.json` written by 0.5.0 still in force lifts every
    check but a stale reading until it ends (`wi-brain-governor-override-scope`, above).
  - `brain wave add X.Y.Z` refuses a release other than the computed one; `brain item set wave-sN
    props.release=X.Y.Z` pins another (`wi-brain-wave-ids-decoupled`, above).
  - A `config.json` that exists but cannot be read or parsed (a merge's conflict markers, say), or a `BRAIN_CONFIG`
    that names a missing file, turns the locked floor on, failing closed, whether or not the brain sets `floor`:
    the guard then refuses what the floor refuses and every call a check cannot judge, an edit of that config.json
    and any git command but reads in its checkout included, where 0.5.0 refused only commits and pushes. The owner
    repairs the file in their own terminal, outside a Claude Code session.
- **What a brain gets by itself**, with no key: `brain telemetry` reads the sovereign collector's export at zero token
  (once the collector runs; the account dropped from its records once `brain bundle apply sovereign` has written its
  new configuration and the collector is restarted, « Fixes »); `brain release prepare` and `brain release pin` for
  a maintainer's version and pin PRs; `brain wave close-merged` closes a wave's items from its merged PRs; `brain wave
  add` gives `wave-sN` ids, legacy `wave-X.Y.Z` waves keep theirs and read as before, and `brain wave rename` renames
  one once, by a plan then `--write`. `BRAIN_NOW` and `BRAIN_FAULT` (the virtual clock and the injected faults) are
  for tests: on the real `~/.brain` a command refuses to run while one is set.
- `brain audit`: a repo's `waive` globs in `projects.yaml` also take a test module of `test.links` and a doc of
  `doc.links` (a test that checks data no module stands for, a template a new brain copies), listed as waived with
  their reason; any other check of a test or a doc is never waived. A glob written before for modules and scripts
  (a template's `"plugins/**"`) now takes the tests and docs it matches too (`wi-brain-engine-debt`, batch 1).
- A frozen store's files (`tests/fixtures/stores/<tag>/`) are no test modules any more, as they were no docs: their
  hooks no longer count as tests of a feature (`FEATURES.md`'s Tests cell, once `brain sync` derives the links again).
- `brain mcp`'s server reads a refused request's body before it closes: on Windows the client got a reset instead of
  the 401, and `brain health ipc` said « not the MCP server » of a healthy one; the test of that probe made steady
  the same way. `brain quiet --off --dry-run` ends the quiet and only prints the sum-up (its help says so).
- The engine's own debt, batch 1: `FEATURES.md` rendered again, `brain quiet`'s command tested (42 % to 97 %).
- `brain usage allow` lifts checks, not the whole usage governor (`wi-brain-governor-override-scope`): by default the
  memory and session caps (`memory`, `sessions`, `brainstorms`), a quota threshold only when named (`--check
  critical`, which lifts `warn` too, `--check warn`; repeatable), a stale quota reading never (reading it again is one
  `get_usage` call). A lifted check lets the next one decide, each refusal names the allow that lifts it (or says none
  does), an allow adds to the one in force, and each allow and its end (ended or expired) are lines of the guards
  ledger, with each call it lets through; `brain usage guard` shows what the hook decides under the override. `BRAIN_GUARD_ALLOW=usage:CHECK` now lifts that check only (`usage` and `all` still lift every check). An
  `allow.json` written by 0.5.0 lifts every liftable check until it ends, but no longer a stale quota reading, which
  it lifted then. On by default, with no key (« On by default », below).
- The merge driver resolves two more things a wave's integration resolved by hand (`wi-brain-merge-generated-files`).
  A node's status both sides moved merges by its order (todo, then doing or blocked, then done; pending, then
  reached), and for each prop both sides changed the later side's value is kept whole: a branch's « doing » merged
  with the close on the default branch keeps the close, its PR and its notes. Statuses of one rank (doing and
  blocked) or of no common order (done and dropped), a prop the later side deleted while the other changed it, and
  any other key changed both ways stay a conflict. `brain reference`'s pages (`docs/reference/**/*.md`) are views
  once `.gitattributes` names them: one side kept and the path marked, then rendered again (`brain refresh` for a
  brain's own render, `brain reference --write` for a public one). `brain merge-driver install` now lists the lines a
  repo's `.gitattributes` lacks (`--json`: `missing`): a brain's views where the repo holds `notes/graph`, the
  reference's where it holds `docs/reference/`; without the line git merges those pages as text, as before.
- A value that breaks a schema's `pattern` is no longer printed back in the error (`brain.schema`, every schema:
  `brain record check`, `brain config --check`, `brain check`...): the error names the field's path and the value's
  length; an enum's or a format's error prints the value only when it is a short plain word (no `@`, no UUID, at most
  40 characters), else its length, so an e-mail address or an account id never reaches a terminal or a log
  (`wi-brain-session-provenance`).
- Waves, after the review of their ids (wi-brain-wave-ids-decoupled): `brain wave close` reads `--carry-to` against
  the plan once the wave is closed (after a jump, `--carry-to X.Y.Z+1` is the wave that follows, not a second one), a
  created wave goes last and pins its release only when it is not the computed one; a dropped wave holds no release
  (its id still resolves); a later wave labelled as the current wave's jump is said ambiguous. `brain check` refuses a
  pending pinned release a jump left behind, a `props.seq` of 0 and a place two waves hold; the closure refuses a
  version PR that leaves a pending wave below it. `brain wave rename` rewrites only YAML values, the generated files
  too, makes a default title « Wave sN » and refuses a NEW that is another wave's former id. `brain review stamp`
  records the wave's id (`wave_id`, additive) and `brain review score` counts it in its wave's release now.
  `brain wave import` lives in `brain.waveimport`.
- Waves get ids without a version (wi-brain-wave-ids-decoupled, the owner's WAVES-3 to WAVES-5): `brain wave add`
  creates `wave-sN` (N its place, `props.seq`) and its release is a computed label, the next patch after the wave
  before it, unless pinned (`props.release`); `brain wave close X.Y.Z` writes `props.shipped_as` and, when the release
  jumped to the next minor or major, closes the current wave by that version, so the later waves' releases follow
  without an edit; `brain wave check`, `release_check.py --store` and `brain wave close` resolve a wave by its id, a
  former id (`props.renamed_from`), its label or what it shipped as. New `brain wave rename WAVE [NEW] [--write]`
  renames a legacy `wave-X.Y.Z` once. Legacy waves keep their ids and read as before. `brain wave add X.Y.Z` now
  refuses a release other than the computed one (a store's first wave names it), which 0.5.0 accepted: to plan
  another release, add the wave with no release, then pin it, `brain item set wave-sN props.release=X.Y.Z` (« On by
  default », below).

## 0.5.0 — 2026-11-13 — Typologies, privacy and measured plans

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then run the installer's `-Apply` instead. Do it on every
   machine of the fleet before this engine's records reach them: the DDR record gains two optional fields
   (`links.rules`, `links.notes`, written by `brain decision ask --rule ... --note ...`), which an engine at 0.4.0
   reads with a note and refuses in strict mode (CI, `BRAIN_STRICT=1`), so until every machine and the brain's CI
   run 0.5.0, ask with neither flag. The event schema changed its descriptions only: an event either engine writes
   reads the same in both. The standards schema did too, but the profiles a standards row or a project's
   `standards: {profiles: [...]}` may name grew to every id of the typology catalog, which 0.4.0 notes and refuses
   in strict mode (below, « Optional, read by 0.5.0 only »). With `$BRAIN_GRAPH_PYTHON` set, that Python needs this
   tag's `research_graph` package: brain runs `python -m research_graph` there and no longer falls back to an older
   copy in a registered project, so a graph command fails until it has it or the variable is unset.
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered and its close-item skill.
   Until then a session's `midsession.sh` keeps its older fast path, so a first prompt that asks for a coordinator is
   not marked as a chain root by itself (`brain handover root` still marks it), and its close-item skill gives the
   definition of done without the clauses of the item's typologies (`brain item clauses ID` prints them).
3. **Clear the public check's new findings**, in each checkout of `public.repos`, before its next push: `brain check
   --public` there. It now also refuses the names the brain's own registries declare, from the day each is declared:
   the machines (`config.json` `hosts` and their aliases), the people (`identity`, `members.yaml`), the projects and
   their repos (the registry), the specs (`docs/specs`' file names) and the modules (the module registries' names,
   ids of 4 characters or more); and, as its `graph` check, the personal graph's ids (an ADR's or a DDR's id of any
   store of the registry; a `wi-`, `adr-`, `feat-`, `ddr-`, `spec-` or `les-` id of a project that is not the repo's
   own) and an ADR's title (its first 8 words). Every deny term now matches in every spelling of its separators
   (`acme-lab` also matches `acme_lab`, `Acme Lab` and `acmelab`): the derived names, and also the hand-written
   `public.deny` lists and the scope tree's terms (`public.deny_from_tree`), which matched only as written at 0.4.0,
   so a checkout that passed then can get new `denied` findings of a term it already held. Until a checkout is
   clear, the commit and push guards refuse it, `brain boundary`'s readiness fails and step 4 does not stamp it. A
   derived name that is public (a third-party tool a project reads, an engine capability a module is named after)
   goes to `config.json` `public.public_names` with its reason (15 characters or more), by a PR of the brain;
   `public.derive` narrows the sources (absent: all; `[]`: none). `public.public_names` clears derived names only: a
   finding of a hand-written or scope-tree term is cleared by saying it in the repo's own words, by narrowing the
   term in `public.deny` (or the scope tree), or by `public.allow` for a file where the term is expected, never by
   `public.public_names`; any other finding is said in the repo's own words. A registry the
   terms are derived from that cannot be read (a YAML error or a conflict marker in `projects.yaml`, `members.yaml`
   or a module registry) now makes the public and secret guards refuse every commit and `brain check --public` exit
   2: fix it (`brain check --all` names it) or narrow `public.derive`.
4. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`: each local
   checkout of `public.repos` in the registry); a checkout with findings (step 3) is named and not stamped: run
   `brain check --public --refresh` once they are cleared. By hand, `brain check --public --history` in a checkout
   they skipped (uncommitted work, named in their output) or outside the registry, before its next push. A spec, a
   machine or a module declared later changes the rules as well: the push guard's refusal then names « a registry
   public.derive reads », and the same refresh answers it.
5. **Fix what `brain check --all` newly refuses**. A CodeRef of a repo no project of the registry registers is now
   `brain audit`'s `coderef.dangling` (P0, ruleset 11; it was listed as not measured): `brain check --all` refuses
   it, and a brain's own root without `--all` warns of it; a CodeRef of another project's repo, or of the project's
   own repo not cloned here, stays not measured. Register the repo (its project's `repos:`, or `brain project add NAME
   --read`) or retire the CodeRef. A scope container's `lifecycle.typologies` (`scopes.yaml`) is read against the
   typology catalog: an id it does not know is a note in read mode and an error in strict mode (CI). Use an id of
   the catalog (`brain typologies`; every id 0.4.0 published is one) or declare the brain's own in `config.json`
   `typologies` (with its `parent` for a sub-profile), by a PR once step 1 is done on every machine.
6. **Give Claude Code's export its headers helper**, only on a machine whose `config.json` `ipc.require_token` names
   `otel-collector` while Claude Code's OTLP export is on: `brain health ipc` now fails there until
   `~/.claude/settings.json` has `otelHeadersHelper` (the collector already refuses that export without it). Declare
   `adapters.claude.telemetry` (`{"enabled": true}`) in `config.json` by a PR once step 1 is done on every machine,
   then run the installer's `-Apply`: its new telemetry step adds `env` and the helper, additions only, a plan first;
   `brain ipc claude-settings` shows what it writes (docs/mcp.md, « Claude Code's export settings »).

What this release newly refuses, with nothing to run until it does:

- **The push guard `merges:stale`**: a `git push` of a branch whose merge of the base is not on the remote yet is
  refused when that merge lost a line or a node, against the base it merged or a fresh one, or resolved a watched
  file against a base that has moved on it since: merge a freshly fetched base again, then push. The owner's
  override is `BRAIN_GUARD_ALLOW=merges:stale`.
- **The secret scan**: the commit guard and `brain check --public` match a PEM private key's whole block and the
  token formats of ntfy (`tk_`), Tailscale (`tskey-`), GitLab (`glpat-`), PyPI (`pypi-`) and npm (`npm_`); under
  `machines/` and `memory/`, `gitleaks:allow` waives nothing, even with gitleaks on the PATH: take the value out.
- **Decision pins**: once a brain pins a decision (`brain adr pin`), `brain merge-ready` (its new `pins` check) and
  `brain review check HEAD --pr N` refuse a PR that touches it until its body says `Keeps ID` or `Overrides ID: why`.
  A brain with no `pins.yaml` has nothing pinned.
- **The chain root's hook**: the guard refuses a session that runs the UserPromptSubmit hook's entry by hand
  (`midsession.py`, `-m brain.midsession`, or `python -c` code that calls it); `brain handover root` marks a root.

Optional, read by 0.5.0 only: an engine at 0.4.0 notes each key or value and refuses it in strict mode (CI), so a
brain sets one by a PR once every machine and its CI run 0.5.0:

- `config.json` `adapters.claude.telemetry` (step 6), `public.public_names` and `public.derive` (step 3), `moved`
  (the table of moves, read by `brain audit`'s `doc.dead-ref`, ruleset 12, and `brain check`) and `typologies` (the
  catalog's labels and the brain's own ids);
- `projects.yaml`'s `lifecycle` key (`typologies`, `stage`), which `brain project new` writes and `brain item clauses`
  reads; `brain project add` registers a project instead of a hand edit;
- a standards profile that is a typology catalog id 0.4.0 does not know (`software`, `api-cli`, `ai-ml`, `infra`,
  `trading`, `hardware-cad`, `hardware`, `creation`, `organisation`, `compliance`), in a row of a brain's own
  standards catalog or in a project's `standards: {profiles: [...]}`; the profiles 0.4.0 published (`cli`,
  `service`, `research`...) read the same in both;
- with no older engine to wait for: a decision pins file, `pins.yaml` beside the decision log (`notes/pins.yaml`
  beside `notes/decisions.md`; docs/pins.md), and `props.gate` on items and milestones (docs/gates.md).

No new engine store: `brain classes --suggest` has nothing to add to `classes.stores` (the chain root's marks are in
`handover/`, `brain project add`'s steps in `ledger/`). `brain init` writes what it wrote at 0.4.0, and the project
templates keep `engine: ">=0.4.0"`.

Nothing to run for the rest.

### Added

- `brain brief` writes « Invariants and failure modes to test »: one line per surface kind the item touches (a store
  or a persisted format, a procedure step, an external system, a write in several steps, a command line, a heuristic,
  a guard, a counted set, a moved test, text into another format), each with what matched it and what to test, the
  public engine's line when a repo it touches is public, then the item's own `props.invariants`; `brain review prep
  --item ID` gives the review's agents the same section, and without `--item` the diff's (`brain.failuremodes`,
  `wi-brain-brief-failure-modes`).
- Decision pins (`wi-brain-decision-pins`, `docs/pins.md`): `brain adr pin ID --touches PATH|CODEREF --holds LINE`
  pins an ADR, an SDR or an answered DDR to the code it governs, in `pins.yaml` beside the decision log (a `holds`
  line is never edited: an override is a new ADR). `brain impact --diff` lists the pinned decisions a change touches
  (`pins` in `--json`); `brain review check HEAD --pr N` (or `--body FILE`) and `brain merge-ready` (its new `pins`
  check) refuse until the PR body says `Keeps ID` for a decision in force or `Overrides ID: why` for one a later ADR
  supersedes (the pins read at the merge base when they live in the changed repo, the logs at the head); `brain adr
  new --reverses` takes an answered DDR's id too; `brain check` warns on a pin of an unknown, pending or superseded
  decision, a malformed row and a decision pinned twice.
- The definition of done by typology (`wi-brain-done-by-typology`, spec-brain-typology-packs E2): a generic sentence
  for every item (documented, verified, linked, integrated, recorded), then the clauses of its typologies, from the
  typology catalog (the software pack's: a PR, a test, the docs in the same PR, the scout, the worktree; research's:
  pre-registered, verdict, reproducible). An item's typologies are its `props.typology`, else its project's
  `lifecycle.typologies`, a new `projects.yaml` key (LC-1; its other keys kept as declared). `brain item clauses ID`
  prints them; `brain item close` takes `--evidence TEXT` beside `--pr`, and requires `--pr` only for an item that
  takes a PR clause, or whose project declares no typology, as before.
- Gates as data (`wi-brain-forecast-gates`, `docs/gates.md`): `props.gate` on a WorkItem or a Milestone, one gate or a
  list, of five kinds: `calendar` (days from a date or an item's end, a reset rule and its daily chance), `count` (a
  counter to reach: `ddr.answered` and `items.done` measured, any other with its own pace), `external`
  (`<project>:<id>`, passed once done), `hardware` (a machine and its ready range) and `go_nogo` (an answer delay once
  the node's dependencies are done). `brain forecast` (model v2) draws each one, waits a milestone on its own gate,
  reads a pending DDR of kind action as a gate of the items it names (timed by the actions done), lists the declared
  gates with what they hold and raises an alert when an item's p80 passes its `due` date; an `after_external` that
  resolves to a done item no longer holds its item. `brain check` warns on a malformed gate, a trigger that names a
  duration with no gate, an `after_external` or external gate that does not resolve, and a `due` without its
  `due_source`. `brain queue` ends with what each gate holds.
- A coordinators' chain root marked by its first prompt (`wi-brain-handover-auto-root`, HANDOVER-1): the
  UserPromptSubmit hook (`midsession`) marks a session in `<BRAIN_HOME>/handover/roots.json` when the desktop app shows
  it owner-started (no parent, no completed turn), its own transcript (found from its id) holds no turn yet and its
  prompt asks for a coordinator (`brain.succession.ROOT_WORDS`); the row's reason names the hook and the owner is told
  (a system message). The guard refuses a session that runs the hook's entry by hand (an interpreter given
  `midsession.py`, `-m brain.midsession`, or `python -c` code that imports or calls it); `brain handover root` stays
  the fallback.
- Claude Code's OTLP export settings come from the brain, never typed by hand (`wi-brain-install-claude-telemetry`):
  config.json `adapters.claude.telemetry` (`enabled`, `endpoint`, `protocol`, `exporters`, `env`, `headers_helper`),
  rendered by `brain ipc claude-settings [--json]` and added by `install.ps1`'s new telemetry step to
  `~/.claude/settings.json`: `env` `CLAUDE_CODE_ENABLE_TELEMETRY` and `OTEL_*`, and `otelHeadersHelper` = `brain ipc
  otel-headers` once config.json `ipc.require_token` names the collector. Additions only (a key already there with
  another value is kept and said), a plan then `-Apply`, `settings.json.bak` kept; the helper off loopback or with
  grpc, and any `*HEADERS*` variable, are refused. `brain health ipc` fails when the collector requires the token and
  Claude Code's export is on without the helper (docs/mcp.md, « Claude Code's export settings »).
- The push guard `merges:stale`: a `git push` of a branch whose merge of the base is not on the remote yet fetches
  the base again (once, bounded) and runs `brain merge-check` against the base as merged and the fresh one. It
  refuses a merge that lost a line or a node, and a watched file the merge resolved against a main that has moved on
  it since (`wi-brain-merge-stale-main-2`; override `BRAIN_GUARD_ALLOW=merges:stale`). `brain merge-check` reads only
  the files main changed since the merge base.
- The table of moves: config.json `moved: {old prefix: {to, date, note}}` (`brain.moves`). `brain audit`'s
  `doc.dead-ref` flags a doc line that names an old prefix, with its new one (ruleset 12). `brain check` in a brain's
  own root warns of the tracked instructions, rules, memory notes, skills, hooks, settings and scripts that do
  (`wi-brain-moved-paths`).
- **One privacy scrub for what leaves the machine** (`wi-brain-privacy-scrub`, brain.scrub): `ledger/errors.log`'s
  lines, a notification's title, text and link, and the free text of the outbox's kept copies have their secrets,
  e-mail addresses, home folders with a user name, this machine's and the fleet's names and the login replaced
  (`<secret>`, `<email>`, `~`, `<host>`, `<user>`); short names and common words (`root`, `runner`, `dev`...) are
  kept; a test corpus (`tests/fixtures/scrub/corpus.json`) holds the cases. The sending host's own field of a
  notification, and what routes an outbox entry (project, key, channel), are kept.
- `brain project add NAME (--read | --existing DIR [--store PATH] | --template T --dir DIR) [--parent NODE] [--floor
  CLASS] [--title TEXT] [--apply]` (`wi-brain-project-add`): a project registered in the brain's `projects.yaml` by a
  command instead of a hand edit, a plan then `--apply`. `--read` writes a read-only entry (title, `access: read`,
  parent, classes), `--existing` the root of a folder that holds a graph store (relative to the registry's main
  checkout, checked to read back from a worktree, absolute when no relative path does), `--template` runs `brain init
  DIR --template T --name NAME` as a logged step and then registers it (refused on a machine without its pointer).
  `--parent` places it in the scope tree, `--floor` gives it a class floor, and the plan says what `public.deny.repos`
  gains when `public.deny_from_tree` is on. The registry as it would be is checked first (an error `brain check`
  would add refuses the write; one already there is left to `brain check`); the entry is appended with the file's
  comments, order and line endings kept, and the write is logged in `<BRAIN_HOME>/ledger/setup-<month>.jsonl`. The
  registry acted on is the one at `--root`, else `$BRAIN_PROJECTS`, else the nearest above the current folder, read
  with its own config.json and scopes.yaml; never the pointer's brain from another folder.
- The new-project wizard, first slice (`wi-brain-project-wizard`, spec-brain-client-standards §8, STD-5): `brain
  project new DIR --kind K [--kind K]... [--stage S] [--template T] [--apply]` asks what the project produces (ids of
  the typology catalog; code products and research first) and its stage, plans (the layers its kinds are proposed, the
  template, `brain init`'s plan), and with `--apply` writes its brain through `brain init`, its registry entry
  recording `lifecycle: {typologies, stage}`. Run again on that brain, the plan shows what the answers change there and
  writes nothing (a PR of that brain). The cockpit's Setup page offers it as « A new project ».
- **The deny terms derived from the brain's own registries** (`wi-brain-public-deny-derived`, brain.denylist): `brain
  check --public`, the commit and push guards and `brain boundary`'s readiness also refuse the names of the machines
  (`config.json` `hosts` and their aliases), the people (`identity`, `members.yaml`), the projects and their repos (the
  registry), the specs (`docs/specs`' file names) and the modules (the module registries' names, ids of 4 characters
  or more), from the day each is declared. `public.derive` picks the sources (absent: all; `[]`: none),
  `public.public_names` keeps a registry's public name out; `brain check --all` warns about a declared name no deny
  list holds. A term matches in every spelling of its separators (`a-b`, `a_b`, `a b`, `ab`), and every term is
  matched by one regex first, so the check stays fast with many terms (Upgrade, steps 3 and 4).
- **The personal graph's ids refused in a public repo** (`wi-brain-public-private-ids`, brain.privateids): `brain check
  --public` and the public commit guard gain the `graph` check: an ADR's or a DDR's id of any store of the registry,
  any other id (`wi-`, `adr-`, `feat-`, `ddr-`, `spec-`, `les-`) of a project that is not the public repo's own, and an
  ADR's title (its first 8 words, whatever the case and punctuation). An invented id passes, as does a file under
  `public.allow`. The engine's own docstrings, a schema and a test no longer quote such ids or titles.
- The review error score (`wi-brain-review-error-score`): `brain review stamp` takes `--pr`, `--item` (its wave
  places the stamp), `--wave` and `--stream`, and keeps the note's finding lines (`- high correctness A.b fixed:
  ...`: severity, lens, root-cause family, outcome, found before or after the merge, covered by a script) as the
  stamp's rows; `brain review score [--wave W] [--json]` counts each PR once by its latest stamp, the confirmed
  findings per PR by severity, lens and root cause, the trend per wave, and the owner's rule: the reviews lighten
  only once the findings per PR fall over two waves in a row. `brain retro --wave` and the cockpit's health tab show
  it (docs/review.md, « The error score »).
- `brain review prep`: a **scope** lens on every diff (a changed line the item does not need, a refactor or a flag
  beyond it leaves the PR as a follow-up item) and the skeptics' **evidence rule** in the packet's README and
  docs/review.md (a negative claim such as « nothing calls it » stands only with the query that shows it and that
  query's coverage) (`wi-brain-review-scope-lens`).
- **The secret scan hardened** (`wi-brain-secretscan-hardening`, brain.secretscan): a PEM private key's whole block
  matches (a ledger line drop takes its body too, not only its BEGIN line); the fleet's token formats are known (ntfy
  `tk_`, Tailscale `tskey-`, GitLab `glpat-`, PyPI `pypi-`, npm `npm_`); `clean_unit` refuses a unit (a note, a rule
  file) whole on a match; `gitleaks:allow` waives nothing under `machines/` and `memory/`, in the commit guard (even
  with gitleaks, which honours the mark) and in `brain check --public`.
- A blocking decision about the owner's rules or notes (`brain decision ask --rule ... --note ...`, `links.rules`,
  `links.notes`) is notified as a pointer only: never its question, options, rule text, id or host.
- `brain check --public --private-text` (brain.privatetext): the tracked files against the personal brain's rules and
  notes, by windows of 8 words, before each tag (docs/release.md, « 3. The tag »); it never stamps.
- Sizes checked against actuals (`wi-brain-size-calibration`): `brain cost review` says a finished item's judged size
  (`props.size`) against the size its active time falls in on the scale (a hit, under-sized or over-sized);
  `brain cost audit` adds « Sizes against actuals »: the window's misses per size and class, the thresholds the
  history proposes (each size's p75 of active hours), and whether the size is kept as `brain cost estimate`'s first
  similarity key: it is, as the `size+class` basis, only while it lowers the backtests' error.
- The typology catalog (`wi-brain-typology-catalog`, spec-brain-typology-packs E1, TYPO-3): one vocabulary of the kinds
  of project for the graph layers' `lifecycle` ids, the project templates' profiles and the standards' profiles. Eight
  entries (`software`, `research`, `hardware-cad`, `creation`, `strategy`, `marketing`, `organisation`, `compliance`),
  each with its column to the Vision's modules (J1 to K4); every id 0.4.0 published is an entry or a sub-profile
  (`cli`, `service`, `ai-ml`... of `software`), and a sub-profile takes what its entry takes (a `cli` project meets the
  standards rows of `software`). The lifecycle's stages, and the standards' stages mapped to them (`mvp` → `build`).
  `brain typologies [show ID --stage S]` lists the catalog and the layers a kind is proposed at a stage; config.json
  `typologies` renames labels and adds a brain's own ids; a scope node's `lifecycle.typologies` is read against it.
  An id the catalog does not know is a note in read mode, an error in strict mode (CI). Contract:
  `docs/typologies.md`.
- `brain uninstall [--purge] [--confirm-recovery STORE...] [--apply] [--json]` (`wi-brain-uninstall-purge`): every
  trace of the brain on this machine its store registry knows, a plan first, removed with `--apply` in the owner's
  terminal: the scheduled tasks this machine installed, the Claude Code plugin and marketplace, the launcher on the
  PATH and the engine's install stores in `BRAIN_HOME`. `--purge` adds the data stores, this machine's device key and
  `BRAIN_HOME` itself: a derived store goes, a store nothing else keeps (truth-local or log), a name no store covers
  and the device key are held until `--confirm-recovery` names them (or `all`) once their recovery copy is confirmed.
  Never Claude Code's transcripts, the brain's repo or a path outside `BRAIN_HOME` (a link has only itself removed).
- A quick-win slot in each wave (`wi-brain-wave-quickwin-slot`): about a fifth of a wave's places (one at least) kept
  for items of size S with a high value; `brain next` and `brain wave plan` say the slot, the wave's items that fill
  it and, while a place is free, the startable quick wins outside the wave (in no wave or a later one) that would,
  with the command that moves one there and leaves it in one wave (`slot` in both `--json`); a closed wave has no
  free place, and the generated `plan_graph.md` leaves the slot out.

### Fixes

- One unified-diff reader for the engine (`brain.diffs`): `brain impact`, the commit guards (secrets, conflict
  markers, the public check), `brain check --public --history`, the digest, the forecast and the changed-items reader
  read a hunk's lines by its counts, so a content line starting `-- ` or `++ ` is never a header, a name with a space
  loses git's TAB, a C-quoted name is unquoted, and the user's `diff.noprefix`, `diff.mnemonicPrefix`,
  `diff.relative`, `diff.suppressBlankEmpty`, `diff.interHunkContext`, colour, external diff and textconv no longer
  reshape what they read; a merge's combined diff counts as added only the lines new against every parent
  (`wi-brain-diff-parser`).

### Changes

- `brain audit` reports an active CodeRef of a repo no project of the registry registers as `coderef.dangling` (P0,
  ruleset 11), instead of listing it as not measured; `brain check --all` refuses it (a warning in a brain's own root
  without `--all`). A CodeRef of another project's repo, or of the project's own repo not cloned here, stays not
  measured (`wi-brain-audit-unregistered-coderef`).
- The engine's tests run in a hermetic environment, an allow list (`wi-brain-hermetic-tests`): every `BRAIN_*`,
  `CLAUDE*`, `GIT_*`, `RESEARCH_GRAPH_*` and `OTEL_*` variable, a GitHub token and the editor are cleared unless the
  conftest pins them or a test sets them, and git reads an empty global configuration and no system one; the suite gives
  the same result from a desktop-app session, a terminal or CI. `tests/test_hermetic.py` lists the variables the engine
  reads and fails on one left set without a reason, and on any `monkeypatch.undo()` in the tests. An owner has
  nothing to do for it: it changes how the engine's own suite runs, not a brain.
- `brain uninstall [--purge]` (Added) asks nothing of an owner who keeps the brain: it runs only when called, a plan
  first, removing with `--apply` in the owner's own terminal.
- The engine no longer repeats the owner's rules word for word (`wi-brain-private-text-rewrite`): the topics a
  default never decides, the budget watch's notices, the done steps of the typologies and the close-item skill, the
  DDR schema's descriptions, the test fixtures and a sentence of the released 0.2.4 section, reworded at the
  owner's request (2026-11-13), say the same in the engine's own words. The derived deny terms
  (brain.denylist) count a worktree of the brain and its main checkout as one brain: a project rooted at the top of
  either gives its repos, not its name; a project in a subfolder keeps its name derived.
- The legacy fallback of the graph engine is gone (`wi-brain-public-deny-derived`): without the `research_graph`
  package in brain's venv, or with `$BRAIN_GRAPH_PYTHON` set, brain runs `python -m research_graph` in that Python
  (else this one) and no longer looks for an older copy in a registered project. The examples of the docs and the
  tests name invented projects, and brain lint's rule commands no longer count a private project's command.

## 0.4.0 — 2026-11-12 — Templates, modules and local services

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then run the installer's `-Apply` instead. This update
   is still the old engine's: it installs into `<BRAIN_HOME>/venv` as before (see the blue-green note below).
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered. Until then a session's
   hooks are the older engine's: they append to the ledgers (`ar`, `ddr`, `events`, the guards, queue, answers and
   cockpit ledgers, the quota readings, the session starts, the notify audit and its held messages) without the
   folder's lock, so sessions writing at once on Windows can still lose or mix lines.
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. From 0.4.0 on, `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`:
   each local checkout of `public.repos` in the registry); this once, the `brain update` that installs 0.4.0 is
   0.3.2's and does not, so run `brain check --public --refresh` in your own terminal after step 1 (the installer's
   `-Apply` from this tag runs it, its `stamps` step). A checkout it skipped (uncommitted work, named in its output)
   or one outside the registry gets `brain check --public --history` by hand before its next push; a checkout with
   findings is named and not stamped, and another local branch still asks its own check.
4. **Declare the new engine stores**, in a brain whose `config.json` declares `classes`: `brain classes --suggest`
   prints the lines it misses for `classes.stores`, to add by a PR: `machine.json` (this machine's identity),
   `facts.json` (its last facts), `locks` (the single-instance locks), `ipc` (the machine's token for the local
   services, secret), `views` (the renderings as of a point, `brain reference --asof`), `merge-ready` (the merge
   gate's stamps), `formats` (the projects' format checks) and `venvs` (`brain update`'s slots). Until then each takes
   its suggested class (secret for `ipc`, sealed for the others) and `brain classes --check` names them as undeclared,
   without failing. A brain with no `classes` block has nothing to do.
5. **Add the documentation graph's lines** to a brain made before 0.4.0 whose store has the `Doc` type, as
   `brain init` now writes them: `notes/docs_graph.md merge=brain` in `.gitattributes`, and
   `- {glob: "notes/docs_graph.md", side: generated, why: "brain sync (brain.docsgraph: the documentation graph)"}`
   among the generated rules of `boundary.yaml`. `brain sync` now writes that view; until the lines are there it
   merges as plain text and the boundary does not know it as generated.
6. **Check this machine's profile and facts**: `brain doctor`, then `brain mod explain ID` for a module you rely on.
   A machine's `profile.json` is now merged key by key over `config.json` `tier.components` (a switch it does not name
   keeps the brain's default), and module ids are accepted in both, expanded to their capabilities. Each fact is now
   true, false or unknown: an unknown fact (never probed, or a probe that could not say) satisfies neither `FACT` nor
   `not FACT` in a `recommend_when`, nor `FACT != VALUE`, so a recommendation, or a `not FACT` or `!=` clause, that
   held on a fact nobody knew no longer does (a requirement on an unknown fact already counted as missing in 0.3.2);
   declare the fact in `config.json` `hosts.<name>` (ecc, battery, encrypted, gpu, type, cluster, roles) where the
   probe cannot say. The first run writes `<BRAIN_HOME>/machine.json` (the name, `$BRAIN_MACHINE` else the host name,
   and a sha256 anchor of the OS install); `brain doctor` prints the `hosts` line to add to `config.json` (optional,
   what tells a reused name or a cloned image). A doubt on the identity holds the memory export, imports going on,
   while it lasts; `brain doctor` names it, and no command answers it: a renamed machine clears when `$BRAIN_MACHINE`
   gives back its first name, or once `<BRAIN_HOME>/machine.json` is removed (the next run takes the name as a first
   sight); a copied `BRAIN_HOME` or cloned image once that machine has its own `BRAIN_HOME` and name (or its
   `machine.json` removed); a name reused, or an anchor given to two names, once `config.json` `hosts` is corrected.
   An install id that cannot be read (a Linux system or container with neither `/etc/machine-id` nor
   `/var/lib/dbus/machine-id`, a Python whose platform is not Windows, Linux or macOS, such as an MSYS build) is a
   doubt that nothing clears in this release, a `hosts` line included, whatever the doubt's text says: that machine
   exports no memory until it has an install id (`systemd-machine-id-setup` or `dbus-uuidgen --ensure`) or runs the
   brain from a Windows, Linux or macOS Python. Under the new optional
   `config.json` `engine.min` (no floor when absent), an older engine writes no DDR and exports no memory, and
   `brain check` says so.

What this release newly refuses, skips or reads differently, with nothing to run:

- **One cockpit and one alerts pass per machine** (a lock under `<BRAIN_HOME>/locks/`): a second interactive
  `brain tui` is refused, and a second `brain alerts --notify` pass (a scheduled one overlapping another) is skipped.
  A signal (SIGINT, SIGTERM, SIGHUP, Ctrl+Break) now stops a command once its ledger line or state write is whole; on
  Windows it exits 128 + the signal's number.
- **Blue-green updates**: the first `brain update` run by 0.4.0 or later (the next release's) installs the new
  version in `<BRAIN_HOME>/venvs/vX.Y.Z`, moves today's real `venv` folder into `venvs/v<its version>` and makes
  `<BRAIN_HOME>/venv` a link to the active slot (a junction on Windows, a symlink elsewhere) only once the new slot
  passes its health gate, a watchdog switching back to the previous slot when one fails; three slots are kept. The
  hooks, the installer, the shim and anything else that reads `<BRAIN_HOME>/venv` follow the link.
- **Signed tags**: `brain update` and the installer now give a tag whose ref names another release's signed tag
  object the verdict `misnamed`, refused under `engine.verify_tags` (off when absent); the installer says whether it
  runs from the commit the signed tag names, never a refusal.
- **Formats**: `docgraph/v1`, `catalogue/v1`, `reference` (`docs/reference.yaml`) and `permissions.yaml` get their
  registered schemas, all new; `docgraph/v1` and `catalogue/v1` evolve additively (an optional key within v1). The
  status document gains an optional `hardware`. `config.json`'s schema grows by optional keys only (`hosts`,
  `engine.min`, `inventory.nodes_file`, `inventory.agent_json`, `scope_types`, `ipc.require_token`, `ipc.mcp_port`,
  `public.deny_from_tree`, `audit.schema_diff_strict`). `projects.yaml` takes the optional `formats:` and
  `migrations:` (and `parent:`, `classes:`, beside the new optional `scopes.yaml`): an older engine notes them and
  keeps them (in CI: refused), so a registry declares them once every machine runs this release. research-graph's
  `schema.yaml` takes the optional `templates:` and `endpoints:`; a schema without them is read and checked as
  before.
- **Templates**: the project templates (`cli`, `data-pipeline`, `local-client`, `research`, `service` and their bases
  `_project`, `_software`) need this engine (`engine: ">=0.4.0"`, for keys such as `takes`); `generic` is unchanged.
  `brain init` now also writes an empty `modules` key and the step 5 lines.
- **Opt-in, off until the owner turns it on**: `public.deny_from_tree` (with it on, a scope tree or registry that
  cannot be read makes the public guard refuse), `ipc.require_token` (the collector's token, with Claude Code's OTLP
  headers then needed), the `infra-node` capability, `audit.schema_diff_strict`, and `brain mcp serve`, which runs
  only when launched, every tool call judged by the guards, strictly.
- **The docs set**: a frozen store (`tests/fixtures/stores/**`) is left out of the docs set and the shape signals, so
  a README under such a folder is no longer a Doc node after the next `brain sync`; nothing newly refused.

Nothing to run for the rest.

### Added

- `brain ipc otel-headers` prints the OTLP export's headers, `{"Authorization": "Bearer <token>"}`, for Claude Code's
  `otelHeadersHelper` setting: the export authenticates to a collector that requires the machine's token
  (`ipc.require_token`) without the token sitting in clear in `OTEL_EXPORTER_OTLP_HEADERS`. Without a usable token
  it prints nothing on stdout and exits 1. A session never runs it: the owner guard refuses it (`keys`) and the MCP
  server's guards refuse every `brain ipc` command (`wi-brain-local-ipc-auth`).
- Checking a decision against the target before it is accepted (`wi-brain-adr-target-check`,
  [docs/adr-target.md](docs/adr-target.md)): `brain adr new --scope S --target ID=COMPAT[:note] --leaves-open T`
  writes a one-way door's Scope and Target compatibility (each future need it touches, compatible, an extension point
  or to review, and what it leaves open; one without the other is written TODO). `brain adr target [--needs] [--json]`
  computes the register of future needs from the graph (the planned features, the pending milestones with a trigger,
  the open items of later waves and of the pending eras) and runs three advisory checks on the one-way doors (an ADR
  with either field, written by the command or by hand as a label or a sentence): `decision.target-compat-missing`,
  `decision.review-trigger-missing` and `decision.target-unreferenced` (an open need of a module the ADR decides that
  it does not cite). `brain docgraph emit` adds the register, the one-way decisions and their `constrains` edges to the
  brain's documentation graph, and `brain docgraph join` runs `decision.target-unreferenced` across the joined graph.
  Two-way doors are never checked.
- `catalogue/v1`, the module catalogue's neutral contract (`wi-brain-catalogue-contract`,
  [docs/catalogue.md](docs/catalogue.md)): a public, versioned JSON format any program may emit for a catalogue of
  modules (its bricks; its modules with their hard and soft dependencies, the machine facts they require, the clauses
  that recommend them, their estimated cost in RAM, disk, VRAM and download, their fallback and licence; the
  distributions that ship them, with a digest and a signature to install offline; and the presets an installer
  offers, base ones and the personas a private catalogue declares), so one installer and one Modules tab read every
  catalogue. Its schema is `schemas/catalogue.schema.json`, registered with the other formats, with an invented
  catalogue of each side of the version in `tests/fixtures/formats/catalogue/v1/`; it evolves by the status
  contract's rule (an unknown key tolerated at every level, a new class, status or preset kind is v2, a typology id no
  catalogue holds yet kept, never refused; `release-check` counts an optional key added to its schema as a patch, as for
  docgraph/v1). `brain catalogue validate FILE...` checks a document against it (exit 1 when invalid or written for a
  later version; no brain needed) and `brain catalogue emit [--out FILE]` prints the brain's own: `brain mod`'s
  modules, the engine and its extras as distributions, and the presets Lite, Default and Recommended.
- A plugged project's cockpit panels and tabs, declared as data (`wi-brain-command-plugins-cockpit`,
  `brain.plugin_panels`): its plugin's `COCKPIT` mapping names each panel's rows (a JSON file under the project's root,
  or a `module:attr` callable), its columns, sorts, filters and help, and its tabs. `brain tui` draws each panel as one
  of its own tables (search, sorts, filters, saved views, columns, palette, detail, `--once`), its tab after Resources
  with no number (`--tab <project>`); its rows are read at the first read and at each probe. An unknown key is kept and
  noted, a plugin that cannot load is noted, never an error. `brain tui --tab` now takes a plugged project's tab too.
- `public.deny.repos` generated from the scope tree (`wi-brain-deny-from-tree`), opt-in by `config.json`
  `public.deny_from_tree: true`: the projects under a class floor of `private` or stricter, set by a container of
  `scopes.yaml` or by the project's own `classes: {floor}` in `projects.yaml` (which also binds its stores), join with
  their repos' names (a repo of `public.repos` left out) the hand list that `brain check --public` and the public guard
  read, so a newly placed private project is denied without a hand edit; `brain scopes --deny` prints them. With it
  on, a tree or registry that cannot be read, a named tree file missing, no tree, or an error of the tree's check makes
  the public guard refuse.
- `docgraph/v1`, the documentation graph's neutral contract (`wi-brain-docgraph-contract`,
  [docs/docgraph.md](docs/docgraph.md)): a public, versioned JSON format any program may emit for a project's
  documentation graph (decisions, documents and sections, milestones, criteria, items, changes, tests, threats,
  modules, owner decisions, findings and the needs of later phases), normalised statuses, edges named as the Brain
  names them (`constrains` with its compatibility included), a source on every node and derived edge, declared links
  with their reason and `confirmed`, and the findings of sixteen named checks with their meaning. Its schema is
  `schemas/docgraph.schema.json`, registered with the other formats, with an invented document of each side of the
  version in `tests/fixtures/formats/docgraph/v1/`; it evolves by the status contract's rule (optional keys added in
  v1, a new type, status or meaning is v2; `release-check` counts an optional key added to its schema as a patch, the
  owner's answer of 2026-11-12). Nothing in it assumes code: a `change` is any reviewed modification, and a producer
  with no code (a research or writing project) emits the same nodes. `brain docgraph validate FILE...` checks a
  document against it (exit 1 when invalid or written for a later version) and `brain docgraph checks` lists the
  named checks; neither needs a brain.
- Reading the documentation graphs of the projects a brain only reads (`wi-brain-docgraph-read`,
  [docs/docgraph.md](docs/docgraph.md), « Reading several documents »): `brain docgraph pin PROJECT --from CLONE
  --ref REF --file PATH` copies an `access: read` project's docgraph/v1 document from a local clone at a commit (`git
  show`, never a checkout), validated, to `docgraph/PROJECT.json` under the brain's root with the commit it was read
  at (`pinned`), committed by PR; the registry entry is unchanged. `brain docgraph join` reads the brain's own graph,
  the pinned copies and the documents the brain keeps for itself as one docgraph/v1 graph, ids namespaced by project
  (`item:example/25`; an edge names another document's node as `item:@example/25`), and runs ten named checks again
  across it, the producers' findings of the other checks kept; exit 1 when a document is left out or an error is found. `brain check` in a
  brain's own root warns on a document under `docgraph/` the join leaves out, and `brain reference` gives each pinned
  project a page under `docs/reference/read/`.
- The documentation graph (`wi-brain-docs-graph`, [docs/docs-graph.md](docs/docs-graph.md)): for a store with the
  `Doc` type, a catalogue of every doc file (its Diataxis kind, `generated` and `dated-spec` apart, its last commit,
  its owner when the doc declares one in its first lines, the nodes it cites, the docs that cite it), declared
  `depends_on` links between doc sections with their `props.reason`, and `doc.stale` at section level: a hand-written
  doc whose cited node changed (its YAML entry) or whose declared parent was committed after its own last commit.
  `brain sync` writes the generated view `notes/docs_graph.md`; `brain check` warns on the docs to re-read and on a
  declared link without its reason; `brain audit --diff` adds an info line `doc.reread` for each doc a change does not
  touch that cites a node it edits; `brain docgraph emit` writes it as a docgraph/v1 document. A brain made before
  can add `notes/docs_graph.md merge=brain` to its `.gitattributes` and the view's `generated` side to
  `boundary.yaml`, as `brain init` now writes them; until then the view merges as plain text.
- Each format as a released engine wrote it (`wi-brain-format-fixture-freeze`): `installer/freeze_store.py` also
  freezes each registered format's file the tag's engine wrote, `tests/fixtures/formats/<format>/v<N>/<tag>.<ext>`
  (ar, config, ddr, event, packs, projects, sr, template; from v0.2.4 and v0.3.1), and `tests/test_formats_frozen.py`
  reads each one strict. `--only-formats` and `--reuse` freeze them alone from a kept freeze. The status document is
  never frozen (a machine's inventory). The engine's own tests only: nothing changes for a brain.
- A signal no longer cuts a write: every command runs under `brain.shutdown.graceful()`, so SIGINT, SIGTERM, SIGHUP
  and Ctrl+Break stop it once the ledger line or the atomic state write in progress is whole, with its `finally`
  blocks run and its locks released; stderr names the signal and the command ends by it (POSIX) or exits 128 + its
  number (Windows). The interactive
  cockpit (`brain tui`) and the scheduled alerts pass (`brain alerts --notify`) run once per machine
  (`<BRAIN_HOME>/locks/`): a second cockpit is refused, a second pass skipped (`wi-brain-graceful-shutdown`).
- Graph templates as layers (`wi-brain-graph-templates`): research_graph's catalogue of the layers real stores have
  proven (work, decisions, records, lessons, ideas, research, data, code, docs_tests, features, operations, fleet,
  rules, delivery), each a layer file with its types, edges and their endpoints, statuses, mode, commands, views,
  checks, GitNexus projection and fictitious examples. `research_graph layers` lists them (and the store's), `show`
  one, `compose` the schema.yaml they make (`templates:` records each layer's version, `endpoints:` the edges'
  allowed types), `add` layers to a store by a plan (a diff of schema.yaml that keeps its text and comments, then
  `--write`), `propose` the layers a typology's stage proposes; `research_graph init --layers` composes a new store's
  schema. `research_graph check` refuses an edge outside its declared endpoints (a schema without `endpoints:` is
  checked as before). A `brain init` template's graph may give `layers:` (the catalogue's and the template's own
  `layers/<name>.yaml`) instead of `schema: default`. The brain's base schema and research_graph init's default are
  unchanged: a test keeps them equal to their layers composed.
- **`brain handover write|check|root`** (`wi-brain-handover-command`, `brain.succession`): the coordinator's hand-over
  note in `<BRAIN_HOME>/handover/`, its own app id first; the Remote Control guard's hand-over conditions checked
  before the calls, with the predecessor an incoming coordinator archives first; and the chain root, the owner's mark
  in their own terminal (`<BRAIN_HOME>/handover/roots.json`, refused to a session by the guard): a root the owner
  started and marked hands over without a coordinator's name, and the coordinators it starts pass the parent
  condition through it.
- `brain handover write --successor NAME` also writes the successor's brief beside the note, `<note>.brief.txt`, its
  first line carrying the word `ultracode` (ultracode on at every coordinator hand-over, the owner's decision of
  2026-11-12); `brain handover wait --successor ID` waits, bounded (default 120 s, at most 600), for the successor's
  first turn before Remote Control on for it, and says to wait again and retry once on a refusal that says it is
  unknown (`wi-brain-handover-command`, its follow-up).
- Item sizes: `brain item add --size S|M|L|XL --size-reason "..."` gives a work item `props.size` and
  `props.size_reason`, the writing session's judgement (S under about 0.3 h of active time, M about 0.8 h, L about
  2 h, XL beyond: to split); `brain item set ID size=...` checks the scale; `brain item add` stamps a work item
  `props.created` and, without a size, prints the line that gives one; `brain check` warns on an open item written
  since then without a size, and on a size without its reason (`brain.sizing`, `wi-brain-item-size`).
- `brain health ipc` (and `--all`; `wi-brain-local-ipc-auth`, `brain.ipchealth`): whether the Brain's local services
  bind loopback and require the machine's token where they can check one, and whether their containers run as a
  user. It checks the token file, the MCP
  server's 401 without the token, and each running container of the Brain's Compose projects and code index (FAIL for
  a port published beyond loopback, a warning as root), and names what takes requests without the token. Under
  `--all` it is silent, probing nothing, on a machine that never made the token and requires none.
- The collector can require the machine's token, opt-in: config.json `ipc.require_token: [otel-collector]` (a new
  optional key, with `ipc.mcp_port`); `brain bundle apply` then renders otelcol-contrib's `bearertokenauth` on every
  OTLP receiver and mounts the token as a secret. Claude Code's export needs
  `OTEL_EXPORTER_OTLP_HEADERS=Authorization=Bearer <token>` then (docs/mcp.md, « The Brain's other local services »).
- One machine identity and facts in three states (`wi-brain-machine-facts`): `brain.machine.name` (`$BRAIN_MACHINE`,
  else the host name) read by the memory sync, the profile and the schedules; an anchor on the OS
  install (a sha256, never the raw id) kept in `<BRAIN_HOME>/machine.json` and checked against `config.json` `hosts`
  (a reused name, a cloned image, a renamed machine or a copied home is a doubt `brain doctor` names, which holds the
  memory export); facts true,
  false or unknown (an unknown fact holds neither way in `recommend_when`); ECC and battery probes; `ecc`, `battery`
  and `encrypted` flattened; each fact's source in `brain doctor` (an infra agent's report behind the new `infra-node`
  capability, off by default; the local probe; a nodes file read at a git ref; `hosts`) and `<BRAIN_HOME>/facts.json`;
  `profile.json` merged key by key over `tier.components`; `config.json` `engine.min`, under which the memory export and
  the DDRs write nothing. New optional config keys: `hosts`, `engine.min`, `inventory.nodes_file`,
  `inventory.agent_json`.
- The guards in the MCP server (`wi-brain-mcp-guards`, `brain.mcpguards`): every tool call of `brain mcp serve` is
  judged before it runs, since other clients run no Claude Code hook. A write tool must declare its effect (a
  `brain` command, a file written) or it is refused; the owner's own `brain` gestures (answering a decision, a
  schedule installed, the machine's token or vault keys made, the engine updated, stacks started, `--arm`) are refused
  whatever the tool; a write's arguments pass the secret scan; then the engine's guards judge the effect, strictly (a
  check that cannot judge refuses, and `BRAIN_GUARD_ALLOW` lifts nothing there). Refusals go to the guards ledger as
  `mcp:<tool>`. `brain.guards.refusals` takes `strict=True` for it; the hooks stay fail-open (docs/mcp.md, « The
  guards »).
- `brain mcp serve` (`wi-brain-mcp-server`): the Brain as an MCP server, in the foreground of whoever launches it.
  Resources: the neutral source's rules, the procedures' files, the decision log's index and one ADR by template;
  prompts: the procedures; tools: the graph's reads (`brain items`, `item show`, `adr show`, `spec show`, `next`),
  `brain check`, the memory notes read and a proposed memory note the memory sync carries by a reviewed PR. Every
  answer passes the secret scan. stdio by default; `--http`: Streamable HTTP on a loopback address only, each request
  with the machine's token. `brain mcp tools` lists the tools. A versioned container definition
  (`packages/brain/container/`: a user that is not root, the port published on 127.0.0.1 only, never restarted by
  itself) builds the image; running it is the owner's decision (docs/mcp.md).
- `brain ipc token [--init]`: the machine's token for the Brain's local services, `<BRAIN_HOME>/ipc/token`, made
  once by `--init` and never printed (docs/mcp.md, « The machine's token »).
- The merge gate (`wi-brain-merge-gate`): `brain merge-ready PR` answers, at zero token, whether a PR may be merged:
  open and not a draft, main not moved under a file it touches since their merge base (a green CI on a stale base is
  not the merged tree; a rename counts by both names), `brain merge-check` on the head against that merge base (a
  head that merged an older main included), every CI check green on the head, the
  review's stamp for the head with no finding open, the public check's stamp for a repo of `public.repos`, nothing
  `brain check --public` refuses in the PR's title and body. Exit 0, a stamp under `<BRAIN_HOME>/merge-ready/` and
  the head to merge (`gh pr merge --match-head-commit`), else exit 1 and the list of what blocks. The new engine store `merge-ready` (`$BRAIN_HOME/merge-ready`, sealed, derived) holds the stamps.
  `brain merge-check`'s check takes the head to read (HEAD by default, as before). See
  docs/merge-driver.md.
- `brain mod list | show | enable | disable | explain` (`wi-brain-mod-command`): the module face of `brain profile`
  on the same files. `config.json` `tier.components` and `profile.json` accept the module ids of the store's registry,
  expanded to their capabilities (a capability named directly wins). `tiers.yaml` capabilities gain `depends_on`
  (hard: pulled at enable, a needed one refused at disable unless `--cascade`) and `uses` (soft). `enable` and
  `disable` print the plan and the cost, and `--apply` writes this machine's `profile.json`. `explain` shows each
  layer (the preset, config.json, profile.json, the dependencies pulled, the scopes' capabilities as declared).
  `brain init` writes an empty `modules` key.
- `brain init`'s three screens (`wi-brain-modules-installer`, `brain.firstrun`), offline and with no telemetry: who
  you are (`--preset`: a preset of the brain's catalogue, Lite, Default or Recommended, or a persona of a private
  catalogue/v1 file, `--catalogue FILE`, on its base preset), your machine (the probe's facts and, per module, whether
  it runs here, its requirements and its RAM, VRAM and disk against the machine, and whether its `recommend_when`
  holds; an unknown fact is said, never assumed), adjust (`--with`, `--without`: each module's box, its cost, its
  hard dependencies pulled, what must be downloaded; a module the machine does not hold, a core or auto one, a
  planned one or one a module on needs is refused). `--interactive` (`-i`) asks the screens in a terminal and ends
  on the same choice as one command. The choice is brain commands, shown in the plan and, with `--apply`, run in
  order after the files and logged in `<BRAIN_HOME>/ledger/setup-<month>.jsonl`: `brain profile set BASE --apply`,
  then `brain mod disable ID --apply` for each module of the base left out (those that need another first), then
  `brain mod enable ID --apply` for each one added; a second apply changes nothing. A distribution to download (a
  pip extra) is named, never fetched. `--tier` now defaults to the preset's base (default for Recommended, frozen
  for the machine by brain profile set). Without these flags `brain init` is as before, and its plan names them.
- The cockpit's Modules page (`wi-brain-modules-tab`, SIGMA-15), in the settings tab: each module of the brain's
  catalogue (catalogue/v1) with its state on this machine and its source (`brain mod list`), its cost, what it needs and
  its fallback, then the distributions read-only. Enter on a module asks on or off (`--cascade` too), shows
  `brain mod enable|disable`'s plan, then `y` writes this machine's `profile.json`, logged as the owner's; off keeps the
  module's data and configuration. `brain tui --once --tab settings` prints the page.
- The old-store fixture (`wi-brain-old-store-fixture`): `tests/fixtures/stores/<tag>/brain/` holds a brain as a
  released engine wrote it through its own commands (v0.2.4, before the Lesson type, and v0.3.1), and
  `tests/test_old_stores.py` runs this checkout's `brain check`, `sync`, `record check`, `item`, `items`, `lesson` and
  `retro` on each, strict. `installer/freeze_store.py vP` freezes the last tag's store, and the version PR's
  `release-check` refuses a version without it (docs/release.md, « The fixture freeze »). For a brain, one change:
  the scout and the Doc links leave a frozen store (`tests/fixtures/stores/**` in any test folder) out of the docs
  set and the shape signals, so a README under such a folder is no longer a Doc node after the next `brain sync`;
  nothing newly refused.
- A JSON Schema for `permissions.yaml` (`wi-brain-permissions-schema`): `schemas/permissions.schema.json` describes
  what `brain.permissions` reads (its sections, a rule's keys), a test keeps it in step with the module's constants and
  the fixtures, and it is registered so that `brain schema diff` and `release-check` compare it like any format's
  schema. It refuses nothing at run time: `brain.permissions` still reads the file itself. A first schema given to a
  format the last tag registered with none is a patch's (`release_check.new_formats`).
- The ranked frontier: `brain next` lists each wave's groups by the owner's priority (a confirmed one before the same
  one proposed), then the owner's order (`props.order`), then value over effort (WSJF: the value derived from the
  features delivered, a milestone moved and the items unblocked, or the owner's `props.value`; the effort from
  `props.size`); the wave's quick wins (size S, high value) come first; `brain next --explain` shows each score's parts
  and the values the owner set; the cockpit's frontier takes the same order, sorts by score and offers Size, Value and
  Score columns (`brain.ranking`, `wi-brain-prioritization`).
- A project's own formats (`wi-brain-project-formats`, spec-brain-data-compat § 3, the owner's PF-1 answer « Opt-in
  run »): `projects.yaml` `formats:` registers each persisted format of a project (id, glob, repo, class, version,
  schema, fixtures, a `check:` command in any language that exits 0 or 1, its timeout) and `migrations:` the glob
  check of its database migrations (`when`, `add`, `repo`). `brain check` judges the declarations always (the shapes,
  then, where the checkout is here, a glob that matches, a schema and a fixtures folder that exist); the commands run
  only by `brain formats check` (or `brain check --formats`): with no shell, bounded (default 120 s, `--timeout`), a
  pass or a fail cached in `$BRAIN_HOME/formats/<project>.json` (a new store, sealed, derived) by the hashes of the
  command and of the files it judges, `--fresh` to rerun. `brain formats list` prints them. The scout (`brain audit
  --diff`) finds a `when` file changed with no file added for an `add` glob: a NEW `format.migration` finding, or a
  `Justified: <path>: <reason>` line. An older engine notes the two keys as a newer brain's and keeps them (in CI:
  refused): a registry declares them once every machine runs this release.
- A project's brain by profile (`wi-brain-project-templates`): `brain init --template cli|local-client|service|
  data-pipeline|research [--stage prototype|mvp|v1|scale]`. Each is the generic brain, its files unchanged, plus the
  profile's standards selection in `projects.yaml` (`standards: {profiles, stage}`), the CI jobs (the tests with
  their coverage, compat-prev: the last tag's tests on the PR's code), the test harness (a virtual clock, fault
  injection, the old formats' fixtures, with its own tests), the format registry's skeleton (`docs/formats.md`), an
  issue template and an ADR template, the boundary's rule for `.github/`, and the graph's layers for the profile.
  A template may `extends` one of the engine's and `append` a fragment to a file the base writes; the bases
  `_project` and `_software` are what the profiles extend. This adds to what `brain init` can write: the release
  that carries it is a minor one.
- `brain check --public --refresh`: `brain check --public --history` in every local checkout of a public repo (the
  registry's repos whose remote is in `config.json` `public.repos`), by the running engine; a HEAD whose stamp is
  still valid is left (`same`), a checkout with tracked changes not committed is skipped and named, one with findings
  is named and not stamped. `brain update` runs it with the engine it just installed, and the installer's `-Apply`
  does too (its `stamps` step), so the push guard no longer refuses the push of each checkout's HEAD after an upgrade
  until the owner re-checks it by hand (another local branch still asks its own check); a finding or an older command
  is said, never an install failure
  (`wi-brain-public-stamp-refresh`).
- The technical reference's arc42 skeleton (`wi-brain-reference-arc42`, [docs/views.md](docs/views.md), « The
  technical reference »): `docs/reference/README.md` now holds the twelve arc42 sections, each from its source in the
  graph, every statement with its status and its id: goals and the pending milestones' triggers, constraints from the
  rules (the decisions that set them, what enforces them), context from the registry, the solution strategy and its
  key decisions, the building blocks (the module pages), the runtime view (hooks, workflows, skills, plugins, MCP
  servers), the deployment view (the project's stacks), the specs in force, the decisions by module, quality as each
  milestone's trigger, its items and their tests (the goals with no test counted), risks and debt (blocked items, debt
  items, open lessons, open questions), and a glossary. The prose a person writes lives in `docs/reference.yaml`
  (`schemas/reference.schema.json`, a new format registered with the others: `goals`, `strategy` and `glossary`
  required; a short intro per section and per module optional); a required field missing fails `brain reference`
  (nothing written) and `brain check` once the reference is kept. The public render takes the goals, strategy and
  glossary of the public repo's own `docs/reference.yaml`.
- The technical reference as of a point (`wi-brain-reference-asof`, [docs/views.md](docs/views.md), « The reference
  as of a point »): `brain reference --asof POINT [--out DIR]` renders it as of a wave (its id or release), a
  milestone or an era (the commit of the day it was reached; a pending one as of now, with its target view: its
  trigger, the features and items planned in it), a date or a git ref. The store, the DDR records, the modules
  registry (another store's included), `docs/reference.yaml` and `projects.yaml` are read from git at that commit
  (nothing checked out), and the README gains « Changes since » the wave reached before: decisions taken and
  reversed, features whose status changed, items done, modules added. It is written under
  `BRAIN_HOME/views/reference/<project>/<point>/`, never into the repo. The reference's section 3 now reads the
  repo's `projects.yaml` from the file itself, so a rendering as of a commit reads that commit's.
- `brain schema diff --against <tag>` (`wi-brain-schema-diff`): what a change of the JSON Schemas and the graph
  stores' `schema.yaml` narrows (a property removed, a field newly required, an enum or a type narrowed, a bound
  tightened, `additionalProperties` closed, a node type, an edge type or a status removed), and whether the PR's
  `Compat:` line resolves it (`Compat: migration <id>` with the format's `v` bumped and its fixture, or
  `Compat: breaking <adr-id>`). The scout (`brain audit --diff`) shows it as a `schema.narrowed` line: an info line by
  default, NEW under the new optional config.json key `audit.schema_diff_strict`. CI's advisory `schema-diff` job runs
  it on every pull request (docs/formats.md, « The schema diff »).
- `--scope REF` (a node of the scope tree and its subtree; `global` is `--all`) on `brain queue`, `tui`, `usage`, `cost`
  (estimate, review, audit), `audit` and `permissions`, as on `status`, `resume` and `digest` (`wi-brain-scope-tree`);
  `brain permissions --requests --scope` keeps its meaning, a level's start.
- The scope tree as data (`wi-brain-scope-tree`): `parent:` places a project of `projects.yaml` (a read-only project
  and a tenant mount too) under a container of the new optional `scopes.yaml` (beside `config.json`; `config.json`
  `scopes`, `$BRAIN_SCOPES`) or under another project; `config.json` `scope_types` renames or adds a type of the
  catalogue. `brain check --all` checks the tree (a known parent, no cycle, ids unique across projects and containers,
  a known and accepted type, a class floor never under an ancestor's, a warning past six levels); `brain scopes`
  prints it; `brain status --scope REF` shows a node's subtree (`global` is `--all`), and so do `brain resume` and
  `brain digest`; `brain sync` writes
  `notes/scopes_graph.md`. Without `scopes.yaml` and `parent:`, everything stays flat under Global, as before.
- **The standards registry's consumers** (`wi-brain-standards-registry-consumers`), for a project that declares
  `standards:`: `brain review prep` adds a standards lens of its `review-lens` rows (`brain standards lenses`);
  `brain audit` measures `standards.gap` (P2, never in the scout; ruleset 10), a row whose check covers neither a
  repo's language nor a slot its `tools:` declares; `brain standards rules` prints its `rule` rows as rules text;
  `brain standards ci` prints a GitHub Actions skeleton from its `check` and `measure` rows with an adapter.
- **The background waiter's hint** (`wi-brain-stuck-waiters`, `waithint.sh`, `brain.waithint`): a Bash or PowerShell
  call run in the background whose `until` or `while` loop has no deadline, no process check and no check that its
  file is still there gets one line of hook context (bound it, exit when the file or process is gone, stop the
  background tasks before the cleanup), never a refusal; `BRAIN_WAIT_HINT=0` turns it off. The brief's after-merge
  lines and close-item's step 5 add: no background task left at the cleanup or the archive (the app refuses to
  archive a session with live work).
- Targeted tests (`wi-brain-targeted-tests`): `brain test --changed [BASE]` selects the test modules a change touches
  by the store's coverage map (`coverage/<repo>.json`, or `--map FILE`) and runs them first: the tests that ran a
  changed module's functions or import it, and those of its importers, transitively; a changed test, or a
  `conftest.py`'s folder; the tests that start a Python process. Fail-safe: no map, a dirty or foreign one, a file
  coverage cannot see (docs, data, a shell test), a module the map never measured or a deleted one widens the answer
  to the whole suite, and static evidence only adds a test. It starts
  in shadow mode: the selection runs, a widened answer is left to the CI's whole suite, and each run is a line of
  `<BRAIN_HOME>/ledger/targeted-tests.jsonl`; `--strict` runs the whole suite when the answer widens, `--list` and
  `--json` print the selection, `--inert GLOB` declares paths no test reads. See docs/tests-graph.md.
- **`BRAIN_TEST_ROOT`** (`wi-brain-test-speed-2`): one folder (made absolute) for the bulk of the brain suite's
  temporary files: pytest's temporary folders under `<root>/tmp` (`PYTEST_DEBUG_TEMPROOT`, so pytest keeps its
  numbering and its last three runs; an explicit `--basetemp` wins) and the harness tests' venvs under
  `<root>/venvs`; unset, the system's temp folder as before. The engine's own scratch files, git's and pip's still go
  to the system's temp folder. A short folder keeps pip's paths in those venvs under Windows' length limit and is one
  place an owner can exclude from an on-access antivirus scan (about 10 % of the suite's time measured with pytest's
  temporary folders excluded); the engine never changes the antivirus (`packages/brain/README.md`, « Tests »).
- **`BRAIN_TEST_WORKERS`** (`wi-brain-test-speed-2`): the number of workers `pytest -n auto` (or `-n logical`) starts
  for the brain suite (`tests/conftest.py`, xdist's `pytest_xdist_auto_num_workers`), the strict form of xdist's
  `PYTEST_XDIST_AUTO_NUM_WORKERS`, which it wins over; unset, xdist decides as before, and an explicit `-n N` wins.
  Measured on a 16-thread Windows machine without psutil (`-n auto` = 16), three runs each with the machine shared: 16
  workers 229/308/281 s; 24 workers a crash at start on one run (a worker's platform query timed out with 24 starting
  together), then 262/237 s; 32 workers 259/257/246 s. No clear gain, so nothing changes by default.
- The cockpit's settings tab (the comma, `wi-brain-tui-settings`): every setting with its value, the file or variable
  it comes from and how it changes, page by page (Cockpit, Identity, Brain, Permissions, Setup; `brain.settings`).
  The cockpit's own settings in `<BRAIN_HOME>/tui.json` are edited there with Enter and apply at once: the theme, the
  timezone, the language, each panel's free title, and two new ones, `refresh` and `probe` (how often the files are
  checked and the probes run; `--refresh` and `--probe` now win for one launch only). The brain's settings (identity,
  `$BRAIN_HOME`, `config.json`, the registry, the engine pin, the profile, the stacks, the notification routes, the
  code index, the scope types, `permissions.yaml`, Claude Code's settings) are shown with the command that changes
  each and never written from there; a secret is named, never shown. `brain tui --once --tab settings` prints the
  pages.
- The cockpit's setup wizards (`wi-brain-tui-setup`), on the Setup page of the settings tab (`brain.wizards`): the
  first run (the profile Lite, Default or Recommended), the stacks to enable, the modules, a project to add, the
  notification channels (ntfy, Telegram and its chats, the routes), the permissions, the machines, the code index, a
  new brain from a domain template, Claude Code's settings and the checks. Each is the brain's own commands, never a
  hidden edit: its choice, its exact command with its plan run first, then the apply on `y`, run as the owner's,
  logged in `<BRAIN_HOME>/ledger/cockpit-<month>.jsonl` and refused in a Claude Code session's shell. Claude Code's
  settings, a project added to `projects.yaml` and a permission granted stay a plan with the owner's command; a
  secret is never typed there, only named.

### Fixes

- `brain update` and the installer no longer verify a release tag whose ref was pointed at another release's signed
  tag object (an account that can push but holds no key, rolling the machines back to an older signed tag): the
  signature covers the tag object, not the ref's name, so the object must now name the tag itself and a commit;
  otherwise the verdict is `misnamed`, refused under `engine.verify_tags` (`wi-brain-install-verify-tag`).
- The capture ledgers (`ar`, `ddr`, `events`), the guards, queue, answers and cockpit ledgers, the quota readings,
  the session starts, the notify audit and its held messages are appended under their folder's lock, in one write, as
  the exec ledger is: sessions' hooks writing at once on Windows no longer lose or mix lines; a hook still on an
  older engine writes without the lock until its plugin is updated (`wi-brain-ledger-append-lock`).
- **A coordinator's successor just started gets its Remote Control at the handover** (`wi-brain-rc-handover-starting`).
  The guard's `handover-on` case (and `handover-off`'s successor test) refused a successor the outgoing coordinator
  switched on seconds after `start_session`: it had no transcript yet, so its state read `unknown`. A successor in the
  desktop app's session files, not archived, started by the caller, with a coordinator name and no transcript yet
  now counts as starting when its own app file's `createdAt` is at most 10 minutes old (`HANDOVER_START_S`); an older
  one, or one whose `createdAt` cannot be read, stays refused. Nothing else is widened (docs/guards.md, « Remote
  Control's three exceptions »).
- `brain audit` and its scout (`brain audit --diff`) no longer hold the technical reference's generated pages to
  `doc.links` and `doc.dead-ref` (`wi-brain-reference-scout`, audit ruleset 9): a doc whose first lines open with
  ``GENERATED by `brain reference` ``. Nothing in such a page is fixed by hand: a module page with no feature or item
  names no node, and a quoted title may name another repo's path; its sources are the graph's. The scout refused a
  brain's first commit of `docs/reference/` for them. Every other doc is checked as before, a generated README
  included (its text is the repo's `readme.yaml`).
- **Three tests that failed under load are fixed, not retried** (`wi-brain-test-speed-2`).
  `test_sessions::test_a_masters_earlier_transcript_raises_no_alert`: the test rewrote the app's file with a cli id of
  the same length, and on NTFS the second write could land in the same mtime tick, so `sessions.app_index`'s cache
  (by size and mtime) kept the earlier metadata; the tests' `app` fixture gives each rewrite a newer mtime.
  `test_memory::test_hook_scripts_end_to_end`: the fake gh holds the detached job at a gate the test opens once the
  hook has returned, instead of a 10 s bound a loaded machine overran. The docker-marked
  `test_docker_compose_config_accepts_the_rendering` waits 120 s for a cold docker client, not a check's 15 s.
  Fewer git processes per run: `test_release_check`'s tagged repo is made once per worker and copied, and
  `make_repo.commit` reads the new sha from the branch's ref file (`conftest.head_sha`).

### Changes

- `brain perf --usage` lists apart, with how each is reached, the commands that never run from the CLI by design: a
  command module's `RUNS_VIA` declares a subcommand wired (a hook, another command or a schedule runs its code:
  `brain capture`, `brain decision announce` and `view`, `brain docs check`, `brain memory sync`) or run on demand (the
  vault's, the spool's and the identity's owner gestures, `brain memory status`, `brain down`, `brain standards show`,
  `brain docs render`); they are no longer gaps, nor make their feature unused. The close-item procedure's step 2b
  now runs `brain cost review <id> --record` after the retro, and `--record` no longer writes a zero review on an item
  no session of the token ledger served (it prints `not recorded: <id>`) (`wi-brain-adoption-gaps`).
- The installer says whether it runs from the commit the signed tag names (`verify   this installer runs from that
  commit`, else a `note` with its own HEAD and `+changes` when tracked files differ): the tag's check runs inside the
  tag's own code, so it cannot vouch for that code; a statement, never a refusal. `docs/identity.md` (« Signed
  releases ») gives the offline checks a brain's own bootstrap runs on its engine clone before running it: the tag
  annotated and signed by a key of `allowed_signers`, the clone's HEAD its commit, no tracked file changed
  (`wi-brain-install-verify-tag`).
- **The parallel tests steal work** (`wi-brain-test-speed-2`). `pytest -n auto` with no `--dist` now schedules with
  pytest-xdist's `worksteal` (`tests/conftest.py`; pytest-xdist 3.5 or later, pinned in the CI): an idle worker takes
  tests still queued on a busy one. Measured on a 16-thread Windows machine, alternating runs: the idle
  worker-seconds at the end of the run fell from about 400 to about 125 and the workers' utilisation rose from 88 %
  to 96 %, with the wall time unchanged (233-236 s against 236-247 s). On that machine the suite is bound by process
  creation (some 10,400 git calls, about 55 git starts per second at most), so busier workers wait longer per git call.
  `--dist load` gives the old scheduling back.
- The typology doors kept open before the release (`wi-brain-typology-pretag`, spec-brain-typology-packs E1, E1 bis,
  E1 ter). The project base `_project` writes nothing of a code host: the GitHub issue template and the boundary's
  `.github/**` rule move to `_software`. `research` extends `_project` and takes the parts of `_software` it uses by a
  new template key, `takes: {an engine template: [the brain's paths]}`, instead of extending all of it. Every
  template's output is unchanged (a test hashes each one). A pack key of `source/packs.yaml` this engine does not
  know is kept and noted in read mode, refused only in strict mode (CI), as a top-level key already was, so a later
  brain may add pack keys (`typologies`, `layers`...). The README says that the templates' profiles and stages and
  the graph layers' `lifecycle` ids follow one typology catalog still to come, and that an unknown id is tolerated.
- `brain update` installs the new version beside the running one, in `<BRAIN_HOME>/venvs/vX.Y.Z` (a venv made from
  the interpreter the active one was made from), runs a health gate there (`brain --version`, `brain doctor --quick`
  in the brain's root, the guards letting `git status` pass), and only then switches `<BRAIN_HOME>/venv`, now a
  link to the active slot (a junction on Windows, a symlink elsewhere), which the launcher on the PATH follows; a
  watchdog runs `brain --version` through both after the switch and switches back to the previous slot when one
  fails. The first
  such update moves the installer's real `venv` folder into `venvs/v<its version>`. Three slots are kept. The hooks,
  the installer and the shim keep reading `<BRAIN_HOME>/venv`; a new home store, `venvs` (sealed, install), is
  declared (`wi-brain-update-blue-green`; the layout of `ddr-2026-11-12-blue-green-engine-slots`).

## 0.3.2 — 2026-11-11 — Standards, contracts and resilience

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then run the installer's `-Apply` instead.
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered.
3. **Refresh the public stamp**: run `brain check --public --history` in each public repo's checkout before its next
   push. A stamp is valid only under the engine that made it, so the push guard refuses the old one until then.

Nothing to run for the rest. What this release could newly refuse or newly run is off until the owner turns it on, each
an optional key, default off: `engine.verify_tags` (signed release tags), `session_archive.enabled` (the session
archive, which also needs gitleaks), `integrity.sidecars` (sha256 sidecars of the truth-local stores), `modules.store`
(a module registry read in another store) and a project's `standards:` in `projects.yaml` (the standards it follows).

### Added

- The module registry's map of realisations (`brain.modulemap`): a `modules.yaml` entry can carry hand-written
  fields beside the document ones (`wanted`, `capabilities`, `depends_on`, `uses`, `ai`, `realized_by` with each
  realisation's project, kind, what, paths, ref, licence, state, contract, ships_in and retire, and `map_review`),
  described by the new registered format `schemas/modules.schema.json`. On the store that keeps the registry,
  `brain modules --check` (exit 1) and `brain check` (a warning) validate an entry that carries `realized_by` or
  `map_review`, and only such an entry: its shape, the module ids it names, the capabilities (`tiers.yaml`), the
  projects (the projects registry), the paths of a realisation that exists at their ref when the project's
  checkout is on the machine, a wanted module with neither a realisation nor an open item; a wanted module with no
  item done or open and no realisation that exists, 90 days after its `since`, is a warning. The view gains the
  realisations, the map's gaps and the declared dependencies still to classify, and `brain modules --json` gains
  `map` and `map_problems`. A registry with no entry that carries the map, and its view, are unchanged.
- `brain perf --usage [--since 28d] [--top N] [--json]`: command adoption at zero token (`brain.adoption`). The CLI
  registry crossed with the engine's exec ledger (runs per command and subcommand, split into those a session typed
  and the others: a hook, a scheduled task, a script; the commands that never ran), with a mini scan of this
  machine's transcripts (hand reads of a brain's graph, decision logs, journals and views that a read command
  answers; hand edits of the files a command writes) and with the features (a have feature whose commands never
  ran). Each gap comes with what to propose: the read hint, a hook wiring, a procedure line, or wire, document or
  retire; nothing is refused (`wi-brain-command-adoption`).
- `brain <project> <subcommand> ...`: a project's command plugin, named under its `plugin` key in `projects.yaml`
  (reserved until now), runs its subcommands (`brain.plugins`). The value is an entry point of the group
  `brain.plugins` or `module:attr`; the plugin is a command module (`register` and `run`, as brain's own) or a
  callable `main(argv)`, so a project's own CLI plugs in unchanged and stays a shortcut of `brain <project>`.
  `brain --help` lists the plugged projects without importing them; a plugin that cannot load fails its own run only
  (exit 2); `brain check --all` reports a `plugin` that is neither empty nor a string and a project named like one
  of brain's commands, whose plugin would never run. A registry without the key, or with `plugin: null`, behaves as
  before (`wi-brain-command-plugins`).
- External formats under contract (`wi-brain-external-contracts`, docs/formats.md « External formats »): the capture
  hook counts the keys of Claude Code's hook payloads it does not know or misses, and the Stop hook the transcript
  records of an unknown type or without a key it reads, in `ledger/contracts.json`; a first sighting goes to
  `errors.log` and the next SessionStart health names it once, and nothing is refused. The status document that
  `brain doctor --json` prints is published as `schemas/status.schema.json`, a new format (`status`) with its fixtures
  in `tests/fixtures/formats/status/v1/`: any contract id of config.json `inventory.schema`'s pattern, default
  `brain.status/v1`. Real-shaped fixtures of each captured hook payload and of a transcript are in
  `tests/fixtures/claude/`.
- Negative controls for the stranger test's harness: `stranger_test.py --fault rewrite|truncated-ledger|unreached|wrong-engine`
  injects one fault into the upgrade test, and `pytest -m harness` (CI's `harness-controls` job, on a pull request that
  touches the harness) requires each a no-go at the step that guards against it, and the run without a fault a go; a
  test refuses an engine workflow step that writes a command substitution to `GITHUB_OUTPUT` without testing that it is
  not empty (`wi-brain-harness-negative-controls`; docs/formats.md, « Negative controls »).
- The hook contract between the bash hooks and Python (`wi-brain-hook-contracts`, docs/formats.md « The hook
  contract »): `brain sync` renders `hooks/contract.txt` beside the plugin's hooks (config.json's rules and the
  engine's version as flat lines), which `inject-rules.sh` reads instead of the first `"rules"` array in config.json's
  text; the budget and announce `.mark` files and `cache/node-clis.txt` end with a format line that today's bash
  checks (another format starts Python), after the lines an older plugin copy reads, so its bash keeps working; each
  hook passes its `brain_version` to Python, and the SessionStart health says when the session's hooks and the engine
  differ. Every hook now spells `<BRAIN_HOME>` as Python does on Windows (`%USERPROFILE%\.brain` before `$HOME`), and
  the health says when two `.brain` folders exist.
- Integrity of the engine's truth-local state files, opt-in (config.json `integrity.sidecars: true`, or
  `BRAIN_STATE_INTEGRITY=1`; off by default): each save through `brain.stateio` writes a sha256 sidecar beside the
  file (`<name>.sha256`: the hash, size and mtime) and each load checks it. A file whose size and mtime match but whose
  hash does not (bit rot) is set aside with a note (the copy kept, never saved over); one another writer changed since
  (an older engine) loads and gets a fresh sidecar; a missing sidecar loads as before (`wi-brain-integrity-checks`).
- Language adapters (`wi-brain-lang-adapters`, [docs/standards.md](docs/standards.md), « Language adapters »): a repo
  declares the reports its own tools write in a new optional `projects.yaml` key, `repos[].tools` (`{lint|typecheck|
  test|coverage|format: {report, format, tool}}`; formats SARIF, JUnit XML, Cobertura, lcov, coverage.py's JSON,
  istanbul's summary); `repos[].lang` does not change. The engine reads the reports and runs no tool. `brain audit`
  measures a new check, `lang.report` (P2, ruleset 8), for a repo that declares `tools:` only: a report missing or
  unreadable, no test run, failed tests, lint, type or format findings, coverage under 50 %. The scout,
  `test.coverage` and `test.links` still read Python only. `brain standards check` counts a
  standard whose `adapter` slot a repo declares as covered on that repo's language. A repo without `tools:` is read
  as before: nothing is newly refused. An older engine notes `tools` as an unknown repo key (refused in CI's strict
  mode), so the key lands in a registry once its CI runs this engine.
- The module map reads the features and the done items too (`wi-brain-module-backfill`): in a store with
  `modules.yaml`, `brain modules` counts how many features and done items carry a `props.module` (the view's new line,
  `--json`'s `features`, `features_unplaced`, `done_items`, `done_unplaced`, `warnings`), and `brain check` warns,
  never fails, about one with no module, `none` without its reason, or a module the registry does not know;
  `brain modules --check` lists them as warnings, its exit code still the open items' only. The public render of
  `FEATURES.md` never shows the Module column (the module ids are the owner's platform's): a public `FEATURES.md` an
  earlier engine rendered with it, and `notes/modules_graph.md` (its new line), are stale until the next `brain sync`.
  The technical reference reads these modules.
- The module registry can be kept in another store and imported from the platform's documents
  (`wi-brain-module-registry-import`). `config.json` `modules.store` (optional, default none) names the store of the
  projects registry whose `modules.yaml` a store without its own reads (`<project>:<store>` or a project's name;
  only the stores under `config.json`'s folder): its items keep their module checks, and its view names that
  registry. An imported entry (`source` a list of documents, or `imported` a day) is validated by
  `brain modules --check` and warned of by `brain check`: its document fields, the documents read with their dates,
  the day of the import, the dependencies it declares; a hand entry is checked as before. The view of a registry with imported entries gains
  the generated counts (in the tree, proposed, by brick), the documents read and the divergences the import
  reported; `brain modules --diff [REF]` says what changed since the registry at a git ref (modules added and
  removed, document fields and hand fields changed). The engine never reads the documents: an agent session writes
  the import. A registry with no imported entry, and its view, are unchanged. Turning `modules.store` on is the
  owner's opt-in to the module checks on the stores that then read it: their view is written by the next
  `brain sync` (stale until then, an error of `brain check` under `views.strict`).
- **External calls retry, then step aside** (`wi-brain-net-resilience`). One helper, `brain.net`, now carries the
  engine's calls to GitNexus (its API and MCP endpoint), docker in `brain index`, the ntfy and Telegram channels and
  `git ls-remote` (the update check, `brain tidy --remote`): a read that fails quickly (refused or reset, a DNS
  miss, an HTTP 429/502/503/504) is tried again twice with exponential backoff and full jitter, a POST only when it
  was surely not handled (refused, 429, 503: nothing is sent twice), a timeout never. A call that finds its service
  down (a timeout, a connection that still fails) opens the service's circuit breaker for 5 minutes
  (`<BRAIN_HOME>/net/breakers.json`, store `net`, sealed, truth-local): its next calls are skipped at once and said
  in one line, so a service that is down costs one timeout per window. An HTTP status is an answer and never opens
  it; `brain update` reads the tags even with it open; `BRAIN_NET_BREAKER=off` tries every call for a run. A call
  that succeeds behaves as before.
- **A failed notification waits in the outbox instead of being lost** (`wi-brain-outbox`). When no channel delivers
  because none was reached (refused, a DNS miss, HTTP 429/503, its breaker open), `brain notify send`, a blocking
  decision's notification and an alert's `resolved` message are kept in the sealed local outbox
  (`<BRAIN_HOME>/outbox/queue.json`, store `outbox`, sealed, truth-local) under an idempotency key made of their
  content: queued once, dropped when the same message is delivered later, replaced by a newer message of the same
  key. A timeout or a reset is not queued (the message may have arrived). Every alerts pass sends what is due again,
  after 5 minutes, then twice as long each time (at most 6 h, full jitter), and gives an entry up after 12 tries or
  7 days. A refusal (HTTP 401) is not queued; nor is an open alert (the pass already sends it again) or the quiet
  mode's summary (it stays held). `brain notify status` says how many wait.
- Generated READMEs (`wi-brain-readme-sync`): a repo opts in by holding `readme.yaml` at its root (a new format,
  `schemas/readme.schema.json`: what the repo is, why, how to start, its notes, the commands its README quotes).
  `brain docs render [--write [--force]] [--repo R] [--dir PATH]` writes its `README.md` from the engine's template
  and the facts of their sources (the features recap with a link to the repo's `FEATURES.md`, written too; each
  quoted command's usage from its `--help`; a private repo's active specs, recent ADRs and pending milestones), a
  public repo's render neutral. `brain docs check` exits 1 when `readme.yaml` misses a field, a quoted command is
  gone, or `README.md` is not the render; `brain check` runs it (a stale README is a stale view), `brain audit`
  measures `readme.yaml` and `help.quoted` in an opted-in repo, and close-item renders and checks it. A repo without
  `readme.yaml` is never read: nothing is newly refused. An existing `notes/audit.md` changes its not-measured lines
  (`readme.yaml` and `help.quoted` say « not opted in », `help.quoted` now for every repo) at its next
  `brain audit --write`.
- The release preview: CI's advisory `release-preview` job runs `release_check.py --preview --base origin/<target>` on
  every engine PR, the version policy applied as if the next release were a patch of the last tag. It names the
  registered schemas that moved since that tag and the pending Upgrade fragments' steps beyond the standard ones, says
  « a patch » or « a minor » and which reasons the PR carries, in the job's summary, and exits 0 whatever it says.
  `release-check` now also refuses, on every PR, a standard step that two pending Upgrade fragments ask, so a PR's
  fragment never copies the standard steps again (`wi-brain-release-preview`, docs/release.md « The release preview »).
- Signed engine releases (STD-3): `brain update` and the installer verify a release tag with `git verify-tag` before
  installing it, against the keys of `members.yaml`'s new `releaser` role, through `allowed_signers`, a file
  `brain identity allowed-signers --write` generates beside `config.json` (namespace `git`; the installer reads the
  file, `brain update` the keys themselves when the brain has a `members.yaml`). After the install, the commits pip
  recorded are compared with the one the signed tag names (a tag moved meanwhile is said). Both say the verification
  either way and refuse nothing by default; `config.json` `engine.verify_tags: true`, an optional key, refuses an
  unsigned tag, one signed by another key, or one that cannot be verified. `brain check` warns when `allowed_signers`
  is no longer what `members.yaml` gives. CI's `release-tag` job says whether the tag is signed, advisory. The release
  checklist signs each tag (`git tag -s`, docs/release.md « 3. The tag »); the owner's key and its setup:
  docs/identity.md « Signed releases » (`wi-brain-release-signing`).
- `brain session-archive run [--dry-run] [--max N]`, opt-in (`session_archive.enabled` in config.json, off by default;
  no scheduled task is created): the agents' transcripts (Claude Code's sessions and their subagents, quiet for 2
  hours, changed since archived) copied line by line with each row a residency filter matches replaced by a stub
  (`session_archive.resident`, `{name: regex}`: the owner's patterns, the engine names no source), scanned by the
  engine's secret patterns then by gitleaks, each line it reports dropped and a second pass required clean, then sealed
  into the spool (`brain.spool.put`, store `session-archive`, class sealed, a new engine store) and indexed by session
  record in `$BRAIN_HOME/session-archive/index.json` (machine of origin, the session's place in the tree, what was
  dropped). gitleaks absent or failing: nothing is archived. `--dry-run` lists what would be archived and dropped and
  seals nothing. `brain session-archive status`; `brain health session-archive` gives the age of the last archive
  (`wi-brain-session-archive`).
- The software catalog of the standards registry (`wi-brain-standards-catalog-software`, `catalogs/software.yaml`,
  [docs/standards.md](docs/standards.md)): 90 standards for code products in ten domains (architecture, code
  quality, concurrency, persistence, distributed systems, security, testing, release, observability, data governance
  and developer experience), each with its profiles, the stage it is required from, how it is enforced and by what
  check, the languages that check covers and how the Brain itself meets it. Every row is proposed until the owner
  validates its domain. A project follows them only once it opts in (`projects.yaml` `standards:`): nothing is
  newly refused.
- The standards registry (`wi-brain-standards-registry`, [docs/standards.md](docs/standards.md)): standards as data,
  one row per standard (its domain, statement, the profiles it applies to, the stage it is required from, how it is
  enforced and by what check, the languages that check covers, how the Brain itself meets it, proposed or
  validated), in catalogs of a new format (`schemas/standards.schema.json`, `v: 1`): the engine's own under
  `src/brain/catalogs/`, and a brain's local ones that a project names. A project opts in with a new optional
  `projects.yaml` key, `standards: {profiles, stage, include, exclude, catalogs}`. `brain standards list|show|check`
  reads them (`check` exits 1 on a broken catalog, an id found twice or an unknown profile, stage or id, and lists
  the applicable standards whose check does not cover a repo's language); `brain check --all` checks every
  project's `standards:`, and `brain brief` lists the project's applicable standards as its invariants. A project
  without the key follows none: nothing is newly refused. A brain older than this one notes `standards:` as an
  unknown key (refused in CI's strict mode), so the key lands in a registry once its CI runs this engine.
- `brain spool push`, run by hand: the sealed local spool of the stores that leave the machine (`$BRAIN_HOME/spool`,
  a new engine store, class sealed). It seals each changed store of its set (`spool.stores`, else the ledger, the
  usage and the session records) through `brain vault` after a secret scan, refuses a store whose class never leaves
  the machine, seals a store again when its recipients change, sends what waits to `spool.remote` when one is set (a
  folder), each copy checked by sha256, and keeps the last 3 snapshots per store. `brain spool status` and `verify`;
  `brain health spool` gives the age of the last push without an error. The `spool` block of config.json is optional
  and additive; nothing runs until a first push (`wi-brain-storage-split`).
- The technical reference, generated (`wi-brain-technical-reference`): `brain reference [--write]` writes
  `docs/reference/`, an index of the modules of the store's `modules.yaml` and one page per module (what it does from
  its features; the decisions in force on its nodes, from the answered DDRs with the earlier ones folded, an ADR no DDR
  went to by its title, a superseded one marked; the rules its items deliver, its specs, items done and open, open
  questions), and counts the decisions no module holds; without `--write` it exits 1 when the folder is not the
  render. Once the owner opted in (`brain reference --write`: the project's own render in `docs/reference/`), `brain
  sync` writes it again and `brain check` warns when it is stale on the default branch; a brain without it is not
  concerned, and a page there that is not generated is never overwritten. `brain reference --public --repo R --out DIR` renders a
  public repo's neutral reference by feature domain from its features only, written only when
  `brain check --public` would refuse none of it; the engine's own is in `docs/reference/`.
- `brain wave plan [X.Y.Z] [--at-once N] [--hot NAME]... [--json]`: a wave's lots at zero token (`brain.lots`). The
  open items whose predicted surface (`brain collisions`') shares a file go into one lot, run in the order of their
  `depends_on`; hot files (READMEs, CHANGELOGs, `formats.md`, `FEATURES.md`, `config.schema.json`, `changes/`) are
  counted apart. A lot that holds another's prerequisite comes a round earlier, the lots that unblock the most first,
  at most the sessions cap in force less the master's and the PRs verified at once (3) a round. It prints the
  predicted conflicts, the hot files shared, the items with no known surface and what the memory guard and the last
  quota forecast say now, and refuses nothing; `brain next` shows the current wave's first round
  (`wi-brain-wave-lot-planner`).

### Fixes

- `changelog.py compile` puts a blank line before a fragment that is not a list when it follows another in the same
  section, so a closing Upgrade paragraph such as « Nothing to run for the rest » no longer joins the last numbered
  step; a list after a list still continues it (`wi-brain-changelog-prose-fragment`).
- `brain` no longer raises `UnicodeEncodeError` when its output goes to `NUL` on Windows (`brain items --text x >
  NUL`): `NUL` reports `isatty()` true in the ANSI code page, so the CLI now switches stdout and stderr to UTF-8 with
  `errors=replace` whenever a stream's encoding is not UTF-8, not only when it is not a terminal; a UTF-8 console is
  left alone (`wi-brain-nul-stdout-encoding`).
- `brain retro --wave` reads the numbered waves: `--wave 0.3.2` (or `wave-0.3.2`) takes the items `part_of` that
  wave and those carried to it by `props.carried_to` (not those carried out of it), with the items whose free-text
  `props.wave` names it, a comma after the release included (`0.3.2, week of ...`); the deep retro of 0.3.1 found no
  item. It also lists the retro notes recorded on the wave's items (`props.retro_notes`, a `notes` key in `--json`)
  (`wi-brain-retro-numbered-waves`).

### Changes

- The three append-only files that grew with no retention are logs of their own now (`stateio.LOG_RETENTION`):
  `usage/starts.jsonl` (the governor's brainstorm starts, 2 months) and `usage/quota.jsonl` (the quota readings, 12
  months) rotate monthly into `<stem>-YYYY-MM.jsonl` like `errors.log`, and the notifications' audit
  (`notify/YYYY-MM.jsonl`) drops the months past 6. `quota.load_readings` reads every monthly file, the governor the
  live file and the newest month, so the month's turn hides nothing (`stateio.log_files`). An older engine after a
  rollback reads only the live file: less history, and its `--observe` may ask for `--resets` until a weekly
  reading is noted again (`wi-brain-logs-unclassified`).
- The read hint starts only on a likely hit (`wi-brain-read-hint-matcher`): its hooks in the core plugin's
  `hooks.json` are split per tool, each Read, Bash and PowerShell hook gated by an `if` condition naming the brain
  files it hints about (`Read(//**/journal.md)`, `Bash(*decisions.md*)`...), so a call that names none starts no
  bash at all; Grep's path is a folder or a glob, which a permission rule cannot match, so a Grep call still starts
  it. The rules do not overlap: a call that names one brain file starts it once. Before, every such call started
  bash (on one machine, 4,854 of 4,981 runs in a week stopped at its fast path, about 85 ms each on Windows). The
  conditions only narrow: the bash fast path and the Python hint decide as before, and the hint stays opt-in
  (`config.json` `hints.read`); `brain sync` renders the new `hooks.json`.
- Before `brain permissions render --write` writes a settings file of a git work tree (a project's
  `.claude/settings.json`, its untracked `settings.local.json`), it backs the file up under
  `$BRAIN_HOME/backup/<project>-<key>/<its folder>` (the sealed backup store, keyed by the repo's path; the last 10
  copies per file, none when nothing changed), never as a `.bak` beside it, so git status stays clean; an untracked
  `.bak` an older engine left beside it moves there too. `~/.claude/settings.json` is backed up beside itself as
  before (`wi-brain-settings-backup-home`).
- An edge of a store listed after its project's first may name an ADR or SDR stub that first store derives (an item
  of a second store `decided_by` an ADR of `notes/decisions.md`): `brain sync` and `brain check` accept it and
  research_graph resolves it in the first store, as any edge between stores (`--foreign-store`). The 0.3.0 rule that
  refused it (« that ADR stub is notes/graph's only ... move the edge ») is dropped, with its error: it only stops
  refusing (`wi-brain-shared-root-stub-rule-drop`). An engine before 0.3.2 still refuses such an edge: write one only
  once every machine of the brain runs 0.3.2 (`brain update`).

## 0.3.1 — 2026-11-10 — Opt-in guards, read commands and identity

### Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then run the installer's `-Apply` instead.
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered.
3. **Refresh the public stamp**: run `brain check --public --history` in each public repo's checkout before its next
   push. A stamp is valid only under the engine that made it, so the push guard refuses the old one until then.

Nothing to run for the rest. What this release could newly refuse is off until the owner turns it on in
`config.json`, each an optional key, default off: `usage.guard.memory_available_gb` (the RAM floor),
`usage.guard.session_hour_measured`, `views.strict`, `hints.read` (the read hint), `audit.norm_lints_strict`,
`audit.feature_coverage_strict`, `features.public_strict` and `identity.require_signed`. A brain that writes
`members.yaml` adds its `boundary.yaml` rule (docs/identity.md).

### Added

- `brain audit` checks the feature coverage, at zero token (check `feature.coverage`, `brain.feature_coverage`,
  ruleset 6): in a package whose `commands/` lists its own modules (a command registry), each command module (not the
  `_` helpers) and each module beside its `cli.py` must be named by a feature, by an active `implemented_by` CodeRef
  of its file or by a title that says it (`brain quiet`, `brain.stateio`). The full audit lists the ones no feature
  names as info, never counted, in a section per repo (`feature coverage: N of M ...`, the JSON key
  `feature_coverage`, a section of `notes/audit.md`). The scout (`brain audit --diff`) makes one the change adds a NEW
  line and one already there that it touches a DEFER line to the repo's debt item; nothing that passed is newly
  refused (`feature.links` already makes an added unit no feature names NEW). `config.json`
  `audit.feature_coverage_strict` (a boolean, default false) is the owner's opt-in: true, the touched one is a LEFT
  line to fix in the PR (`wi-brain-audit-feature-coverage`).
- Edges between the stores of one registry (`brain.crossstore`): an edge may name a node another registered store
  holds. brain gives research_graph the stores that hold the ids a store's edges name (`--foreign-store`, on every
  run and in-process load: sync, check, the views, the pending questions, `brain impact`), so the store loads and its
  board and roadmap show the other store's node by its id and store (`wi-x (parent:notes/graph)`); `brain item link`
  and `brain item add` accept another store's id as one end. `brain check --all` counts the edges between stores and
  refuses one whose end is in no store of the registry on this machine, as the store's own check already did; without
  `--all` a brain's own root warns of it. A store whose edges name only its own ids runs as before
  (`wi-brain-cross-store-edges`).
- Dependency probes, loud fallbacks (`wi-brain-dependency-probes`, `brain.depprobes`): `config.json` `probes`
  declares a token-free probe per external dependency of a capability, with the machines it runs on, of four kinds
  (`file-age`, `json-age`, `command` with no shell and its output never shown, `http` with no header and its URL
  never shown), each with its own timeout (a command past it is killed with every process it started, and a probe
  still running never holds the process at its exit). The alerts pass runs this machine's probes when the brain's own project is
  in scope and raises `probe:<name>` at the probe's level for each one that is not OK (sent once, resolved once, by
  the pass's notify path); each run is recorded in `<BRAIN_HOME>/probes/state.json` (state, last OK, since).
  `brain status` shows a probes row once one runs here, the cockpit's health panel a line; `brain probes [--last |
  --list | --kinds] [--json]` runs or lists them; `brain config --check` checks the declarations.
- The feature matrix split by repo: each repo's `FEATURES.md` lists the features whose `repo` it is, and a checkout
  that is a clone of a public repo (one of its git remotes is in `config.json` `public.repos`) gets the public render
  (`brain features render --repo R --out <checkout>/FEATURES.md --write`): a feature's new optional props
  `public_title` and `public_id` stand for a title or an id that names the owner or a private project (the graph
  keeps both), only the repo's own code, tests and docs are shown, and no spec, ADR or work item of the private
  brain; the render warns about what `brain check --public` would still refuse in it. `brain audit` (check
  `features.md`) compares each repo's file with its own render, public or not, and its fix names the `--repo`/`--out`
  command for a repo other than the store's; in a public clone that check accepts the full render too, unless the new
  optional `config.json` key `features.public_strict` is true (the owner's opt-in, default false: nothing that passed
  is newly refused). `brain features set` checks a `public_id` is a feature id no other node
  or feature has (`wi-brain-features-repo-split`).
- Identity, standalone (`wi-brain-identity`): `members.yaml` beside `config.json` declares a brain's people (their
  `person_id`, public SSH ed25519 signing keys and age recipients), accounts, organizations and tenants, and their
  roles per project or tenant (`schemas/members.schema.json`). An answer of the owner-decides class (money, keys,
  accounts, visibility, heirs, scheduled tasks) may carry a detached signature, `records/ddr/<id>.sig`, made in the
  owner's own terminal with `ssh-keygen -Y sign` (namespace `brain-decision`) and verified by `brain check` with a
  decider's public key; the engine never signs nor reads a private key. New command `brain identity check | unsigned
  [--write DIR] | payload ID | attach SIG|DIR`. The board marks an owner-decides answer `(signed)` when its signature
  verifies, `(signature not verified: brain identity check)` when it does not, else `(unsigned, relayed by session
  S)`, and `asked.by` names the asking session, else the owner: never `unknown`. Nothing is
  refused by default: without `members.yaml` nothing is checked, and with it the findings are warnings until the
  optional `config.json` `identity.require_signed: true` makes them errors (docs/identity.md). Writing `members.yaml`, add its
  rule to `boundary.yaml` (personal side, docs/identity.md).
- `brain audit --diff` reads four cheap norms in the AST of each Python file a change touches (`brain.norms`, ruleset
  7): `norm.timeout` (a subprocess call or `urlopen` without `timeout=`, a `Popen`'s `communicate()` or `wait()`
  without one), `norm.encoding` (a text `open()`, `read_text()` or `write_text()` without `encoding=`),
  `norm.naive-time` (a naive `datetime.now()`, `today()` or `utcnow()` stored as text, in a dict or a JSON dump) and
  `norm.secret-argv` (a token, password, secret or API key variable in a child's command or env). What a change adds
  is an info line, never blocking, and a NEW line under the optional `config.json` key `audit.norm_lints_strict:
  true`; the occurrences already in a touched file are DEFER lines to the repo's debt item, one per file and norm
  (`wi-brain-norm-lints`).
- Read commands, so sessions stop reading a brain's files by hand (`brain.reads`): `brain item show ID [--history]`
  (the item's props in full, its edges both ways, the ids its props name, its blockers, the ADRs behind it (direct,
  inherited, superseded) and its specs, the DDRs that name it; `--history` its changes from git), `brain items` with
  filters (`--status`, `--all`, `--priority`, `--wave X.Y.Z|ID`, `--milestone`, `--prop K[=TEXT]`, `--text`,
  `--type`, `--repo`, `--limit`), `brain adr show REF [--titles]` (an ADR's text by id, title or the start of its id,
  else the ADRs that decide a node such as a rule), `brain spec show REF [--section N | --toc]` (a Spec node, a Doc id
  or a path) and `brain journal last [N] [--titles]`; each takes `--json` and loads the graph in brain's own process
  (no `research_graph` on the PATH). A PreToolUse hint (`readhint.sh`, `brain.readhint`), never a refusal: when Read,
  Grep or a shell command that reads targets a registered brain's graph YAML, decision log, journal or generated
  views, one line of hook context names the command that answers; bash builtins until the call names one of those
  files. The hint is opt-in (about 0.2 s per Read and Grep call, which had no hook before): `brain render --target
  claude` (`brain sync`) registers it in the core plugin's `hooks.json` only when `config.json` says
  `"hints": {"read": true}` (a new optional key, default false: not registered, no call pays its cost); while it is
  on, `BRAIN_READ_HINT=0` turns it off in a session. The close-item procedure, the brief (`brain brief`, « How to start ») and
  the generic `CLAUDE.md` template name the commands (`wi-brain-read-commands`).
- `brain usage` shows the subagents and the workflow agents apart (`wi-brain-usage-workflow-agents`). Their
  transcripts (`<session>/subagents/agent-<id>.jsonl`, `<session>/subagents/workflows/<run>/agent-<id>.jsonl`) were
  already read with the session that launched them and counted in its cost. Each ledger row now also says whose that
  cost is (`agents`): the plain subagents by label (the `description` of their `.meta.json`), and each workflow run by
  its id, with its agents, days, phases and labels (the meta's, else the run's `journal.jsonl`; a label written once
  the agent's transcript stopped growing is read at the next scan). `brain usage` prints
  the split between main threads, subagents and workflows; `--by workflow` lists each run with the session that
  launched it, `--by agent` each agent's label, and the summary adds the workflow runs when there are any. A message
  that a subagent's transcript holds is counted once, as the subagent's, even when the parent's transcript copies it.
  `brain usage quota` adds the cost of a session-hour over the last 7 days, the agents' cost included (`session-h`,
  kept in `quota.json`), as information. The usage guard's parallel-sessions cap uses it only when you opt in with
  config.json `usage.guard.session_hour_measured: true` (default false), and then when it is above
  `usage.guard.session_hour_usd`: on a machine whose sessions run workflows, that cap is lower and a new session can be
  refused where it used to pass. By default the cap keeps the configured `session_hour_usd`, so nothing that passed is
  newly refused. `brain usage guard` shows the measured value and whether it is applied (its `session-h` line), and a
  `sessions` refusal names the session-hour it used. The ledger's scanner is now `SCAN_V` 3, so the next
  `brain usage` scans every transcript still on the machine again.
- `brain views`: one writer of the generated views (`brain.views`, `docs/views.md`). Without a flag it lists the
  views git tracks (a `GENERATED by` marker in their first lines or a `_generated_` name, as the merge driver knows
  them), where the checkout stands, those changed or staged here and those the merge driver kept from one side
  (`--json`). On a branch, `--unstage` takes the staged views out of the index after `git add` (the working tree keeps
  them for the branch's checks) and `--reset` puts every view back at HEAD before a merge of the default branch (a
  deleted view included). `--write`, in a worktree at the default branch's tip (refused in a main checkout), runs brain
  sync's writes, the audit view (`--no-audit`: not) and brain check by the default branch's strict rules (whatever
  `views.strict`), lists the files it changed and, with `--commit`, commits those alone, never when its check fails
  nor when HEAD lacks `origin/<default>`'s tip (fetched first unless `--offline`); it refuses another engine than the
  pin unless `--force`, and its flags without `--write`. To use it, after each merge: from a worktree at the default
  branch's tip (`git worktree add -b chore/views-<date> <path> origin/main`), `brain --root <path> views --write
  --commit`, then push and merge that commit; a branch may then leave its views uncommitted. A brain worked on its
  default branch itself regenerates there with `brain sync`, as before. A branch that still commits its views keeps
  working: the merge driver's view kind stays the fallback. The scout (`brain audit --diff`) no longer asks a branch
  for a fresh `FEATURES.md` (its check `features.md` is `never` in the scout): the full audit and the default
  branch's check do (`wi-brain-views-one-writer`).
- `brain check` (and `brain refresh`, which checks) say the stale generated views by where the checkout stands: on
  the default branch (HEAD on origin/HEAD's target, else main, else master) a warning naming `brain views --write`, for
  the decision queue, the links graph, the plan and module maps, and now the records' graph, `FEATURES.md`, the kanban
  and the roadmap; on any other branch one `views:` line, no longer a warning; outside git the warnings as before.
  Nothing newly refuses by default (`wi-brain-views-one-writer`).
- `config.json` `views.strict` (a boolean, default false): how an owner opts in to the one writer's rules. True,
  `brain check` and `brain refresh` exit 1 on a stale view on the default branch, and `brain audit --write`,
  `brain coverage --write`, `brain features render --write`, `brain decision view --write` and `brain modules --write`
  refuse another engine than `config.json` `engine.pin`, as `brain sync` does (`--force` writes anyway). Before
  setting it, check the main checkout (`brain check`) and, where it names a stale view, regenerate from a worktree at
  its tip with `brain views --write --commit`, then merge that commit (`docs/views.md`; `wi-brain-views-one-writer`).

### Changes

- Finished sessions archive themselves (`wi-brain-archive-after-merge`). The close-item procedure's step 5 says the
  session that merges its own PR archives itself once its after-merge steps are done (the main checkout pulled, the
  backlog ticked, the journal note written, its report given: the archive is its last act), the owner's standing
  authorization standing for their yes; a coordinator archives its children as soon as a report says merged and
  verified, without asking again; never another running session (the self-archive is the one mid-turn archive
  allowed, the final tool call of the merging session's turn) or one with uncommitted, unmerged or unverified work;
  and the owner's app setting `auto_archive_inactive_days = 7` is the token-free net, which the owner sets and no session
  changes. `brain brief` gains an « After the merge » section with the same clauses (`brain.brief.AFTER_MERGE`;
  config.json `brief.after_merge` replaces them, `[]` drops the section), and the generic rules template counts the
  archived session in its definition of done. Tests check that the procedure, the brief and the template keep saying
  it.
- Every store the engine writes under `$BRAIN_HOME` has a class (`wi-brain-classes-home-stores`, COMPAT-6):
  `brain.classes.ENGINE_STORES` grows from 6 to 35 (usage, budget, forecast, announce, handover, inbox, features,
  cache, memory-sync, schedules, alerts, notify, secrets (secret), the telemetry collector's data, stacks, telemetry,
  code-index, code-map, public-check, reviews, backup, tui.json, update.json, personal.json, profile.json,
  code-index.json, venv, bin, the engine's tag clones), each with a suggested data class and a format class
  (truth-local, log, derived, install, external). An engine store a brain does not declare is no longer an error of
  `brain check --all` and `brain classes --check`: it takes its suggested class (never looser than sealed), the check
  notes it, and `brain classes PATH` and `classes.decide` use that default. A name at the top of `$BRAIN_HOME` that no
  store covers is noted, sealed by default. `brain classes --suggest`, for a brain that already declares classes,
  prints only the engine stores it misses; `brain init` declares them all. `brain classes` lists the sources the
  engine reads and never writes: the desktop app's session metadata, read through a closed list of keys (never
  `lastTurnReport`, `pendingSystemReminder`, `promptAppendSnapshot`, `remoteMcpServersConfig`, `spawnSeed`), its
  worktrees and its shared notes. A test fails on a name the engine's code writes under `$BRAIN_HOME` that the list
  does not hold, and another on a text key of the app's metadata reaching a store.
- The usage guard's memory check reads two measures (`wi-brain-memory-guard-two-measures`): it refuses a new session
  or a workflow when committed memory reaches `usage.guard.memory` % (default now 97, was 90) or, once the owner sets
  a floor, when the available RAM falls under `usage.guard.memory_available_gb` GB (new; default 0, no floor, so
  nothing that passed is refused; 4 is a sensible floor). Its refusal, `brain usage guard` and
  `brain status` (a new `memory` row) show both measures and name the one that refuses. Committed memory alone (what
  Windows promised, RAM plus page file) refused every start at 93-96 % while a third of the RAM was free. The
  governor's settings cache now keys on the defaults, so an upgrade never keeps the old cap.
- `release_check.py`: a format the last tag did not register (its own `SCHEMAS`) none of whose files exists there
  (a format this version adds, `new_formats`) is reported on its own line and is a patch's; a file new to a format
  that exists, or a format whose files are renamed, still moves it (`wi-brain-release-schema-additive`).
- `release_check.py` reads config.json's schema structurally (`wi-brain-release-schema-additive`): optional keys
  added to `config.schema.json` (none of them `required`) and prose changes no longer make a format move, so a patch
  may hold them; it reports them as grown. Any other change of it, and any change of a record schema (ar, ddr, sr,
  event), still makes the release a minor one (docs/release.md, « The version policy »).
- **Nothing to run for the machine-local state** (`wi-brain-state-safe-io-rest`): `tui.json`,
  `memory-sync/state.json`, `vault/device.json`, the session files under `sessions/` and the budget watch's states
  gain `"v": 1` at their next write, which an older engine reads unchanged. Each may now have a `<name>.bak` beside
  it, and one that was unreadable a `<name>.unreadable-<stamp>`: both are safe to delete once looked at.
  `ledger/errors.log` now moves aside each month as `errors-YYYY-MM.log` (kept six months); an `errors.log.1` left by
  the old 1 MB cut can be deleted. `install.ps1 -Apply` stops on a `~/.claude/settings.json` that is not a JSON object
  (« fix it by hand first ») instead of failing in the middle of its writes, and leaves `settings.json.bak` beside it
  at each write.
- **The rest of the machine-local state goes through `brain.stateio`** (`wi-brain-state-safe-io-rest`,
  spec-brain-data-compat N4; `docs/formats.md`, « Machine-local state »): a backup beside the file, an atomic synced
  write, an unreadable file set aside by the next write, a newer brain's file read but never written. It now carries
  the cockpit's `tui.json` (the keys this engine does not know are kept through a save; `brain tui` says when a newer
  brain's file keeps it from remembering the views), `memory-sync/state.json` (a newer record stops the sync before
  any fetch, in `last.json` and the alert), `vault/device.json` (`device init` and `forget-previous` refuse a newer
  file before the keystore is touched; `device init --rotate` keeps the keys a newer brain added with the same `v`),
  the Stop hook's session snapshot and state, the end-of-turn report, the plan file and the budget watch's
  `budget/<session>.json` (a newer one is left to its brain, the mark set ahead so bash starts no Python meanwhile;
  the prune takes the backups too). A symbolic link is written through: the file it points to changes, the link
  stays.
- **A foreign file is edited in its own keys only**: `brain.stateio.read_foreign` / `write_foreign`, and through them
  `permissions.ClaudeCode.write` (`brain permissions render --write`, `--level session --out`), refuse a settings file
  that cannot be read or is not a JSON object (never replaced) and one Claude Code wrote meanwhile (run again), back it
  up beside itself unless git keeps it as it is (`permissions.kept_by_git`: tracked and unchanged; a gitignored
  `settings.local.json` is backed up), then write atomically. `install.ps1` writes `~/.claude/settings.json` with the
  same policy (`Read-ForeignJson`, `Write-ForeignJson`; an empty file is read as a missing one).
- **The log class**: `ledger/errors.log` moves aside each month, or past 1 MB, as `errors-YYYY-MM[-n].log`, kept six
  months (`brain.stateio.rotate_log`, which never moves a log over a rotated one when hooks rotate at once);
  `stateio.LOG_RETENTION` holds each log class's retention (errors 6 months, the engine's timing 3, the ledgers of
  records kept), and `brain.selftime` prunes through it.

## 0.3.0 — 2026-11-10 — Sigma's home, waves and eras

### Upgrade

From 0.2.8, in this order. This release newly refuses what passed (a project's second store beside its first, a
project at a shared root without its own files, an edge of a second store to a root ADR stub, an `access` value other
than read or write), so it is a minor version, 0.3.0 (`docs/release.md`, « The version policy »). The formats' schemas
do not change (`access` is an additive key of `projects.yaml`, a milestone's `kind` an additive prop of the store, whose
`schema.yaml` stays as it is), but two registered files of what `brain init` writes once (`store` in `SCHEMAS`) do:
`gitattributes` and `boundary.yaml` gain a line each for the new view `notes/plan_graph.md`, which alone would make it
a minor version, and 0.3.0 is one already; `release_check.py` names them. A brain made before keeps its own files:
step 4 adds the two lines. `brain sync` (run by `brain update`) writes that view in a store that holds a wave or an
era, and nowhere else. Steps 1 to 4 apply only where the brain has what they name; do them before installing, since
`brain update` runs `brain sync`.

1. **Move an edge of a later store to a root ADR stub**, where a project lists more than one store. A store after its
   first derived the ADR and SDR stubs of the root's decision logs, as its first store does (every store ran with
   research_graph's defaults); it now covers no decision log (`--no-decisions`), and `brain sync` empties its
   `_generated_decisions.yaml`. An edge of it to one of those stubs (an item of it `decided_by` an ADR of
   `notes/decisions.md`) no longer resolves and fails `brain sync` and `brain check`, each naming it (« that ADR stub
   is notes/graph's only »): move such an edge to the first store or remove it, and drop the `shared_ids` waiver of
   the stub, which turns stale.
2. **Give a project at a shared root its own files**, where the registry lists two projects at one root. The second is
   loaded only once it declares its own `stores`, `journal` and `decisions` (the defaults are the first's files);
   until then no command runs it. `brain check --all` says what to declare, and `brain --project <it>` says why it is
   not loaded.
3. **Give a store beside the first a folder of its own**, where a project's second store sits beside its first (both
   under `notes/`): `brain sync` refuses that store until it has one, since its board was written over the first's.
4. **Add the plan view to `.gitattributes` and `boundary.yaml`**, in a brain that 0.2.8 or older initialised, by hand
   (`brain init` keeps the files it made earlier): `notes/plan_graph.md merge=brain` to `.gitattributes`, and
   `- {glob: "notes/plan_graph.md", side: generated, why: "brain sync (brain.waves: eras, milestones, waves)"}` to
   `boundary.yaml` (a store's view beside its other views elsewhere: the same lines at that path). Until then the view,
   which `brain sync` writes again whenever an item of a wave changes, merges as plain text, and two sessions in
   worktrees conflict on it, as the merge driver exists to prevent; `boundary.yaml` reads it as `notes/**`.
5. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then run the installer's `-Apply` instead.
6. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered.
7. **Refresh the public stamp**: run `brain check --public --history` in each public repo's checkout before its next
   push. A stamp is valid only under the engine that made it, so the push guard refuses the old one until then.
8. **Wait for every machine before an `access: read` entry or a shared root**: such an entry lands in a registry only
   once every machine that reads it runs brain 0.3.0 or later. An older brain (0.2.8 and before) notes the unknown key
   `access` (in CI, under `BRAIN_STRICT`, refuses it) and reads the entry as a full project, at the registry's root
   with the default store, journal and decision log (`docs/formats.md`); a project that shares its root with another
   gets its board written over its owner's by an older brain.
9. **Wait for every machine before the first wave or era**: a store gains one only once every machine that writes it
   runs brain 0.3.0 or later. An older brain reads a wave or an era as a plain milestone: its `brain milestone
   suggest` may propose putting an item under an era (which the new `brain check` refuses), and its `brain sync`
   leaves `plan_graph.md` stale (a warning on the newer machines). `brain wave import --from X.Y.Z` (the next
   release) makes the waves from the items' `props.wave` without turning a release already tagged into a pending wave.

Nothing to run for the rest.

### Added

- **Waves and eras: the plan as one generated tree** (wi-brain-waves-as-releases, wi-brain-eras; brain.waves). A
  Milestone may carry `props.kind`: `wave`, named by its release (`props.release: X.Y.Z`, `props.week` optional), its
  members work items by `part_of`, itself part of a milestone or an era; `era`, its members milestones, its exit the
  Go/NoGo question asked as a DDR once they are reached (`props.exit`, `props.stage_to` and `props.serves` optional).
  `brain check` refuses a malformed or repeated release, a wave holding a milestone, an era holding an item, an item
  in two waves, a `props.carried_to` that names no later wave, a `props.carried_via` that names no wave, and a dropped
  wave that still holds an open item (planned there or carried into it: no live wave would show it); it warns about
  a reached wave that still holds one (the version PR's closure check still refuses it), a wave in no milestone or era, an era without its exit and one whose exit is due
  (`docs/formats.md`, « Milestone kinds »). `brain sync`, its one writer, writes `notes/plan_graph.md` beside the
  store's other views: era > milestone > wave > items, each item with its status and what waits on the owner (its
  `props.open`, its `external_blocker`, the pending DDRs on it), each wave's carried items first, then the startable
  ones; `brain check` says when it is stale. `brain next [--json]` prints the current wave (the lowest release not
  closed): its carried items first, its startable items, what waits on the owner, the other open ones, then the next
  wave, at zero token. The version PR closes its wave (`docs/release.md`, « 1. Before the version PR »): `brain wave
  close X.Y.Z [--carry-to X.Y.Z] [--drop ID]... [--write]` carries each open item by name (`props.carried_to`, to a
  pending wave only, created beside the closed one when that release has none yet; an item carried again keeps the waves it went through in `props.carried_via`) or drops it, then
  reaches the wave, and refuses while one is neither; `brain wave check X.Y.Z` is the rule alone, and
  `release_check.py --store DIR` refuses a version PR whose wave breaks it or is not reached yet (exit 2 for a
  `--store` it cannot read; it imports brain and research_graph from the checkout). `brain wave add X.Y.Z [--parent
  MS]` adds a wave at once, with no DDR (unlike `brain milestone add`: a wave is named by a release, which the owner's
  version PR closes); `brain wave import [--from X.Y.Z] [--write]` proposes a wave per release the items' free-text
  `props.wave` names, from `--from` on (the earlier ones, already tagged, listed and left out), and lists the other
  values for the owner to place. `brain milestone suggest` never proposes a wave or an era. No era is
  created by the engine: an era is the owner's.
- **Projects the brain reads and never writes** (wi-brain-read-only-projects). A registry entry may say `access: read`
  (`write`, the default, is today's: the brain writes the project by PR; any other value is an error, « access is
  read or write », and the entry is not loaded until it is one). Such an entry holds `title` and `access` only, the
  shape of a tenant mount: `brain check --all` names every other key it holds (a root, a store, a ledger, a
  production list, repos...), each a way to write or read into it. `projects.load` never returns one, so sync, check,
  refresh, status, resume, audit, the queue, the cockpit and the guards (the registered repos, the production
  checkouts) pass it by; `projects.get` refuses it (« `<name>` is read only: the brain reads it and never writes
  it »), so does every `--project`; the neutral source refuses it as a rule file's `scope:` or a pack's `projects:`.
  `projects.readonly` lists them; `brain projects` (and `--json`, key `access`) shows them, `brain status --all` and
  the registry's check count them (« registry: 2 project(s), 2 store(s), ids unique; 2 read only »).
- **Projects that share a root** (wi-brain-shared-root-projects). The first project registered at a root owns it
  (`projects.for_root`, `classes.own_project` already read it so; now tested); each next one gets
  `Project.shares_root_with`, spans no repo by default (`repos_of`), and gets its stores' passes only: research_graph
  with its views beside its store and its own decision logs, its specs, its features' statuses, its module map. The
  root's own passes stay the owner's: the records and their view, the decision queue and the defaults, the rendered
  marketplace and AGENTS.md, the links graph and FEATURES.md, the public gate, the engine's skew, the session ids, the
  hygiene line (the queue keeps the owner's name, whichever project asks). Such a project declares its own stores,
  journal and decision log (the defaults are the owner's), none held by a project registered before it, its decision
  logs inside the root; until it does it is not loaded, and `brain check --all` and `--project` say why (fail
  closed: no command writes the owner's files through it; a file of any kind counts, a journal that is the owner's
  decision log too), while the guards and the usage governor keep protecting it (`projects.guarded`: its production
  checkouts stay refused to edits). An owner skipped for its access value (a typo, or `access: read` on an entry that
  still names its root) keeps its root and its files: the next project there stays a sharer and never becomes its
  owner, and `--store` naming the owner's store is refused with the reason (`projects._claimant`). A store whose
  views folder an earlier store at its root uses is refused by `brain sync` (`projects.view_clashes`) and by the
  checks, an owner skipped for its access value included (`projects.holders`). The permissions of a project that spans no repo are its
  root's settings, and its features' statuses come from the root's merged PRs. `brain audit --write` from it is
  refused: `notes/audit.md` is the owner's. Without `--all` or `--project`, `brain sync`, `check` and `refresh` at
  such a root cover every project registered there. Every store but a project's first at a root it owns gets
  research_graph's new `--views` (its parent folder: `ops/graph` writes `ops/kanban_graph.md`) and its decision logs
  (`--decisions`, the project's own from its first store, `--no-decisions` from another store): a project's second
  store no longer writes its board over the first's, nor derives its ADR stubs (an edge of it to one of them is
  named by `brain sync` and `brain check`). `--store` without `--project` runs as the project registered at the root
  that lists that store, with its layout and its passes only (`projects.lister`): the store of a project that shares
  the root never gets the owner's defaults. At a root one project holds, a store it does not list keeps
  research_graph's defaults, as before; at a root several share, `--store` without `--project` fails closed: the store
  of a project not loaded is refused with the reason, and a store none lists is refused too (never run as the owner
  with its defaults). Only `access: read` is read only (`projects.is_read_only`); any other value than read or write
  is invalid wherever the registry is read (`projects.bad_access`): `brain check --all`, `--project` and the neutral
  source's scopes and packs name it (« access is read or write, not 'maybe' »), and it is never loaded, listed or
  counted as read only. And `brain init` starts a template's later graphs beside their store, a later graph being
  known by its place in the template's graphs (also when the first one exists already and is kept). A project's
  `stores: []` holds its root's `notes/graph`, which sync and check run for it (`projects.stores_of`), and a store
  listed twice is refused by `brain check --all`. `brain audit --project` (and `--diff`) refuses a read-only, mounted
  or unloaded project with the reason `--project` gives (`projects.unloaded`). The module map's view sits beside its
  store's board the same way (`notes/modules_graph.md` for the first store, as before), and the resume pack names the
  project's own views. Nothing changes for a project's first store at a root it owns.
- **A scope's rules file may hold its front matter only** (`source/rules/scopes/<id>.md`: scope, title, intro), a
  scope with no rule of its own yet. It renders nothing and locks nothing: `lock:` in it is refused. A file outside
  `rules/scopes/` still needs a rule.
- The upgrade test (`compat-prev`) lays an `access: read` entry and a second project at the brain's root over the
  previous tag's brain, then rolls back over them (`tests/fixtures/formats/projects/v1/newer.yaml`).
- A conflict example in Markdown passes the marker guard and `brain check` when its fence is tagged
  `conflict-example` (`wi-brain-guards-fence-tag`, the owner's choice of 2026-11-10); every other fence is read as
  before, and a diff hunk that starts inside a fence whose opener it does not show is read as unfenced.
- `brain review prep [PR | BASE..HEAD]`, `brain review stamp HEAD` and `brain review check HEAD`: the review before
  the report, its zero-token part (`wi-brain-review-step`, `docs/review.md`). The packet holds the diff, the touched
  files at the head, `brain audit --diff`'s output and the lenses the touched surfaces call for (correctness always;
  security, compatibility, install and upgrade, procedure, tests, docs); the session's lens agents and two skeptics
  per distinct finding read it; the stamp, keyed by the head's full sha, records the counts for the error score and
  is what the merge gate checks.

### Fixes

- `brain adr new` no longer leaves an ADR appended without its edge. A layer file (`--edges-file`, `item add --file`)
  is `nodes/<name>.yaml` or `edges/<name>.yaml` relative to the store, checked before anything is written: the store's
  path given twice (`notes/graph/edges/rules.yaml`, which raised `FileNotFoundError` from `brain.notes.write` after
  the log was written) is refused and makes no folder, and a store with no `edges/` folder yet gets it. A root with
  no graph store is said before anything is written, and a file it cannot write is reported in one line.
- An engine error that only passes through `brain.nowindow`'s wrapper of `subprocess.Popen` is located at its caller
  (`selftime.where`): a child's missing cwd read `brain.nowindow:__init__`.
- `test_mergedriver.py::test_installer_step` expects the driver line of the brain the installer's Python imports
  under `-I`: on a machine whose venv holds a released brain, it no longer fails on every run.

### Changes

- The engine's CHANGELOGs are written from fragments (`wi-brain-changelog-unreleased-collisions`, the owner's choice
  of 2026-11-10): a PR adds `packages/brain/changes/<item>.md` (or `changes/<item>.md` for research-graph), a first
  line `section: Upgrade|Added|Fixes|Changes` then its entry, and never edits a CHANGELOG, so parallel PRs no longer
  collide in one `## Unreleased`. The version PR compiles them with `installer/changelog.py compile X.Y.Z --theme T
  --write`; `release-check` refuses a malformed fragment and a `## Unreleased` section on every PR, and a fragment
  left uncompiled on a version PR. The CHANGELOGs are `merge=brain` in `.gitattributes`, a net for a merge back from
  `release/X.Y` (`wi-brain-engine-changelog-driver`); a clone gets the driver with `brain merge-driver install
  --apply`.

## 0.2.8 — 2026-11-09 — the review fixes

### Upgrade

From 0.2.7, in this order. No schema, store or format changes, and no hand edit of a brain's data is needed.

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then run the installer's `-Apply` instead.
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered.
3. **Refresh the public stamp**: run `brain check --public --history` in each public repo's checkout before its next
   push. A stamp is valid only under the engine that made it, so the push guard refuses the old one until then.

Nothing to run for the rest: `brain sync` (or the installer's `merge` step) rewrites the merge driver's line an
earlier engine wrote, keeping its launcher. The guards refuse more shapes of a third-party install or a piped download
(bash option clusters, launchers' options, Windows shims, corepack) and read `git add -A` and `git commit <path>` for
conflict markers and secrets: a command they now refuse says why.

### Fixes

- `brain.nowindow` also gives no window to a child whose `creationflags` is passed positionally or as `None` (the
  wrapper skipped the first and raised `TypeError` on the second); its review, which #70 never had.
- The session tree and the master's watch after the review of #34 (its medium and low findings):
  - a proposal card (`start_session` with `initiation` `offer` or `own_initiative`) and a call whose result is an
    error no longer make a session a master: a worker keeps its COST-1 checkpoint at 80 %; the app is asked at each
    check whether the owner started a session from the card, and a call that starts it by `proposal_id` counts
    (finding 22);
  - a budget state kept from before the master's watch asks the app at its next check, as meant (finding 53);
  - a subagent's tool call no longer uses up a step's notice: the main thread's next call gives it (finding 25);
  - an unarchived app child with a recorded SessionEnd stays live for the master's watch, its hand-over draft and the
    cockpit's Kids, as `brain sessions` reads it (`brain.sessions.alive`; finding 24);
  - `brain alerts` reads a master's liveness and live children from the session tree at each pass: an archived master
    or all of its children archived close the alert at once (one child of several archived keeps it, one live child
    fewer; a session the app does not know also ends with its recorded SessionEnd), a master waiting on its children
    for hours keeps it, and the state of a transcript the app's master has left (after a `/clear`) no longer raises it
    for up to 14 days (finding 26), assuming the app moves its file's `cliSessionId` to the new transcript after a
    `/clear` (not yet checked against a real one; were it kept, the earlier transcript's stale alert would stay and the
    current one would raise none, as the README says);
  - a session detached to the top level (`lineageDetached`) is no longer its old master's child, and a parent the
    app's file no longer names does not come back from the SessionStart event (finding 27), nor from the brief hash
    that `brain sessions`, `sessions tree` and `sessions show` read by default: the briefs give a parent only to a
    session the app does not know;
  - `brain check` refuses an unknown `local_` stamp only when it is under 7 days old; an older one is a warning (its
    session may have left the app and the ledger's two months), so a valid DDR no longer keeps the check red (finding
    23);
  - a `claude` started from a desktop session's shell no longer takes that session's app id in its SessionStart
    event, its session record, the master's watch, its DDR stamps or the resume pack's Session line
    (`brain.sessions.host_for`; finding 50);
  - a child's report takes its wait and recap from the wrap-up of its last turn only (finding 51), and the 80 %
    hand-over draft shows each child's state now, read from its transcript (finding 52);
  - `brain sessions tree` keeps `--hours` for sessions the app does not know (finding 55), and the options given
    before `tree` or `show` are no longer reset (finding 56).
- The merge driver after the review of #21 (`wi-brain-mergedriver-review-fixes`): a driver that cannot run (its
  launcher gone, an engine without it) no longer leaves ours alone with no conflict marker: its command falls back to
  `git merge-file` when it wrote nothing (exit 2 or more). An older config is rewritten with no step of yours:
  `brain sync` (which `brain update` runs) and the installer's `merge` step bring an earlier engine's line to this
  one, keeping its launcher, and leave a repo with no driver or another driver alone
  (`wi-brain-mergedriver-auto-apply`). A log entry both sides hold (a squash-merged or cherry-picked one, an add/add) is written once, not twice.
  The CHANGELOG union keeps a bullet both added once, with its continuation lines, and never drops a line of a
  released section.
- An exec event's end is never before its start (`wi-brain-selftime-end-before-start`): both come from one clock,
  the end clamped to the start; `datetime.now()` against a start rounded up across a millisecond put it 1 ms before,
  now and then, and the schema refused the event (a test failed on CI with `event.end: before start`).
- The third-party and conflict-marker guards after the review of #26 (`wi-brain-guards-kits-review-fixes`):
  - `guard.sh` starts Python for `claude` then `plugin`, or `skills` then `add`, whatever comes between: a quoted
    `claude.exe` (the desktop app's, by its full path), global options (`claude --model opus plugin ...`) and a line
    continuation no longer skip the guard.
  - Refused now: a here-string glued to its `<<<` (`bash <<<"$(curl ...)"`, `sh<<<...`), an unquoted `eval $(curl
    ...)` or `sh -c $(curl ...)`, a shell, `source`, `.` or python reading the download through `/dev/stdin` or
    `/dev/fd/0` (`curl ... | bash /dev/stdin`, `source /dev/stdin <<< "$(curl ...)"`), `curl ... | python3 -E`.
  - `claude plugin`: global options before `plugin` and the values of `--config`, `--scope`, `--marketplace`,
    `--sparse a b` no longer shift the plugin or source checked; every operand is checked, and `plugin install
    --marketplace SOURCE` is checked as a source. `skills add` through `bun x` and after a launcher's global option
    (`pnpm --silent dlx`, `npm --yes exec`) is refused; `skills add REPO --list` and `-h` pass.
  - Pass now: a process substitution a named script reads as data (`python3 analyze.py <(curl ...)`, `bash
    ./compare.sh <(curl ...)`), and `curl ... | python -I parse.py` (python's `-I` takes no value).
  - Markers: a merge's resolution commits over content the merged branch already holds (a line counts only when new
    against every parent); `git add -A`, `-u` or `-p` with no path read the whole worktree from a subfolder, `:/` and
    exclusions are read as pathspecs, and `-u`/`-p` read no untracked file; `git commit PATH` (`--only`, `-i`) reads
    PATH's working tree (the secrets and public checks too); a pure `git mv` adds no line; a path with a space (git's
    TAB) or C-quoted keeps its setext heading; `.qmd`, `.Rmd` and `.txt` headings pass; only the files whose changes
    hold a marker-like line are read (`git diff -G`), an untracked file is read whole, and a diff git cannot show
    whole is an error in `errors.log`, never a silent pass.
  - After the review of #79: a commit in a folder that is no git worktree when the guard runs (missing, or its `git
    init` later in the call, git's "not a git repository") passes with no `errors.log` entry, as on main, while
    any other failure of that check (git missing from PATH, a timeout, dubious ownership) is a logged error; a
    `.txt` heading passes only under a title no longer than its underline (reST's rule), so a bare `=======` left
    in `requirements.txt` is still refused; bash's option values are no script (`curl ... | bash -o pipefail
    /dev/stdin`, `| bash -o pipefail`, `| bash -O extglob`, `| bash -eo pipefail`, and an `o` or `O` anywhere in a
    cluster, one value each: `| bash -oe pipefail`, `| bash -Ox extglob`, refused; a script's own `-s` no longer
    reads as bash's); a launcher's global option with a value is skipped before its verb (`npm -w pkg exec`, `npm
    --loglevel silent exec`); npm's Windows shims `claude.cmd`, `claude.ps1` and `skills.cmd` are claude and skills,
    and the launchers' own (`npx.cmd`, `pnpm.cmd`, `npx.ps1`, `bunx.cmd`) unwrap too: `npx.cmd skills add` and
    `pnpm.cmd dlx skills add` are refused (`_prog` reads a shim of a launcher, claude or skills; another script keeps
    its name).
  - After the second skeptic round of #79: every check reads `bash -c`'s command past the options' values too, as
    bash does (`bash -euo pipefail -c '...'`, `bash -co pipefail '...'`, `bash --rcfile FILE -c '...'`, `bash -c --
    '...'`): `bash -euo pipefail -c 'curl ... | sh'`, `... -c 'npx skills add ...'` and a production write behind
    `-euo pipefail` were not seen. `corepack` is a launcher: `corepack pnpm dlx skills add`, `corepack pnpm@9.12.0
    dlx ...`, `corepack yarn dlx ...` and `corepack npx skills add` are refused; corepack's own verbs (`enable`,
    `install`, `up`) run nothing.
- **The answers' lane, the rest of the review of #19** (wi-brain-answers-fixes). `brain record ddr` applies the
  one-writer rule to an answer it writes (`--id ID --answer/--other`, or a `--file` that adds or changes one): in an
  agent's session only an answer its own question tool captured (finding 9). `brain decision defaulted --apply` and
  `--seen` no longer write a main checkout on main or master unless `--on-main`, as `brain refresh` (finding 32).
  `--all --seen ID...` takes full ids, each marked in the one project that holds it, every --seen id found and
  checked in every project before any is marked (with `--apply`, the defaults due are taken first and stay taken when
  an id is refused); the queue views are rewritten even when a check refuses (finding 33). `brain refresh` and
  `brain sync` take the low-stakes defaults due before they write the records' graph and the kanban, which showed
  those DDRs pending until the next refresh (finding 35); when a later step of the sync fails, the queue view is
  rewritten all the same, so it never shows a DDR pending that the records hold answered by default. `--captured`
  prints the captures it retired (« retired, never recorded », with each reason; `--dry-run` marks the refused ones)
  apart from the decisions left because they are no longer pending, the only ones `--again` replaces.

### Changes

- A written version policy (`docs/release.md`, « The version policy », wi-brain-versioning-policy): before 1.0 the
  middle number moves for a change an owner must act on or a format that moves, the last for what needs nothing; each
  release has a theme; a fix that cannot wait is a patch cut from the last tag; a release a week, the review fixes on
  it. CI's `release-check` now refuses a patch whose registered schemas changed since the last tag or whose
  `### Upgrade` numbers a step beyond the three standard ones (by their bold titles: **Install the engine**,
  **Restart the Claude Code sessions**, **Refresh the public stamp**), any version whose `### Upgrade` leaves
  out one of these three (a version PR's section numbers them, so `brain update` prints them), a brain section heading with no theme
  (`## X.Y.Z — YYYY-MM-DD — theme`; punctuation alone after the date, `## 0.3.0 (2026-11-16)`, is none), and a section of either CHANGELOG that repeats an entry an earlier section
  released (a fix that cannot wait, left in main's `## Unreleased` when `release/X.Y` merged back; by its text, a
  « No change » line and the `### Upgrade` steps aside). It writes its messages in UTF-8
  to a pipe. Every release up to 0.2.7 predates the policy, and 0.2.7 is the last.

## 0.2.7 — 2026-11-09

### Upgrade

From 0.2.6, in this order. No schema, store or hook changes, and no hand edit of a brain's data is needed.

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then run the installer's `-Apply` instead.
2. **Restart Claude Code's sessions**, so that they run the hooks `brain sync` rendered.
3. **In each public repo's checkout**, run `brain check --public --history` before the next push: a stamp is valid only
   under the engine that made it, so the push guard refuses the old one until then.
4. **Read this if a script of yours runs `brain --project P` from a linked worktree of P's repo:** it now acts on that
   worktree, not on the registry's root. Pass `--root` to choose another.

Nothing to do for the rest: a scheduled task opens no window for its children from its next run, with no reinstall;
`days` and `quiet_hours` are optional; quiet mode creates its two files in `<BRAIN_HOME>/notify` when first used.
Optional: declare `usage.plans` in `config.json` so that `brain usage quota` knows the plan in force; until a plan has 3
converted readings it reports `uncalibrated`.

### Fixes

- A scheduled brain opens no window for its children (`brain.nowindow`): under `pythonw.exe` every `git` or `gh` of an
  alerts pass got a console of its own, in Windows Terminal where it is the default terminal, and took the focus,
  dozens of times per pass. A brain with no console now starts each child with `CREATE_NO_WINDOW`.
- `brain status` reads the quota's clock from `usage.now_utc`, like the rest of the quota: a test that froze that clock
  saw the real time in the status row, and failed on every commit once its fixed reset (2026-11-09 12:00 UTC) had passed.
- `brain <cmd> --help` no longer crashes without a stdout (pythonw.exe, Python 3.10: argparse wrote to None); it
  survives a cp1252 pipe too, the CLI already writing UTF-8 with `errors=replace` (`wi-brain-help-encoding`).

### Changes

- `brain usage quota` converts dollars to percent with the readings of the plan in force only
  (wi-brain-quota-per-plan; config.json `usage.plans`, a reading's own `plan` first): a median across an Ultra and a
  Pro week was neither plan's quota. Until the plan has 3 converted readings (`quota.CAL_MIN`) the conversion is
  reported `uncalibrated` (in the text, the JSON's `uncalibrated` and the `brain status` line), the weekly window is
  not converted, and the 5-hour window is estimated from its latest reading plus the ledger's cost since
  (`window_5h`). The weekly reset is still read from every reading: it is the account's.
- `brain --project P` run from a linked git worktree of P's repo acts on that worktree, not on the registry's root
  (wi-brain-root-from-cwd). An explicit `--root` still wins; a cwd in another repo or a plain folder keeps the
  registry's root.

### Added

- `schedules:` entries take `days` (mon to sun), the days `at` runs on, so that a weekly command can be declared and
  installed like any other (`days: [mon]`): a `ScheduleByWeek` trigger on Windows, `OnCalendar=Mon ...` under systemd,
  the day-of-week field in a crontab. A task whose days changed is planned as an update (wi-brain-schedule-hidden-all).
- **Quiet mode** (wi-brain-quiet-mode): `brain quiet --for 2h` or a project's `notify: quiet_hours: "22:00-07:00"`
  (local time) holds every notification below `critical`; a critical one still goes through. The held ones are summed
  up in one message per project when the quiet ends (`brain quiet --off`, or the next alerts pass). No task is
  paused and no scheduled task is touched: collection and the alerts pass run on. The state is in `brain quiet`,
  `brain status` and the cockpit's health card. A send during a quiet reports `held` (`brain notify send` exit 0).

## 0.2.6 — 2026-11-09

### Upgrade

From 0.2.5, in this order. No hand edit of a brain's data is needed: the upgrade test (`compat-prev`,
`docs/release.md`) installs this engine over a brain 0.2.5 wrote, moves the pin and runs `brain sync`, `brain check`
and `brain record check`.

1. **Check the configuration first**, with 0.2.5 still installed: `brain config --check` and `brain config` (its `file`
   and `personal`). The public and secrets checks now fail closed (wi-brain-guards-fail-closed, COMPAT-4): from
   the install on, every `git commit` and `git push` is refused on a machine whose `config.json` is unreadable or not
   an object, has a `public` (or one of its keys) of another type or a `v` above 1, whose `$BRAIN_CONFIG` names no
   file, or whose `personal.json` names a folder without `config.json` (a renamed personal brain); so too when the
   hooks find no Python that imports brain. An unknown key never refuses. The override is
   `BRAIN_GUARD_ALLOW=public:config`.
2. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. 0.2.5 runs
   this update and only reminds you of the pin. A brain whose `config.json` declares `engine.installer`: merge the PR
   that moves `engine.pin`, then run the installer's `-Apply` instead.
3. **Move the pin and render the hooks.** Run `brain update` again and answer `y`: 0.2.6 now does what 0.2.5 left to
   you (wi-brain-update-moves-pin, COMPAT-5): it writes `engine.pin`, commits `config.json` alone (never pushed) and
   runs `brain sync`, which rewrites `guard.sh` and `health.sh`. With changes in `config.json` not committed, it leaves
   the pin and says so. A brain that declares its installer: run `brain sync` after `-Apply`; its pin never moves
   except by the reviewed PR.
4. **Restart the Claude Code sessions**, so that no older bash hook from the plugin cache keeps running.
5. **Refresh the public stamp**: run `brain check --public --history` in each public repo's checkout before its next
   push (wi-brain-public-stamp-binding). A stamp written by brain 0.2.5 or older has no key, and the push guard
   refuses it, as it refuses any stamp made under another engine, other public rules or with gitleaks gained or lost.
   So this step comes back after every engine upgrade.

Nothing to run for these:

- **The cockpit's number keys now go to tabs** (wi-brain-tui-layout). Nothing to run: 1 is the queue, 2 the sessions, 3
  the frontier, 4 the milestones, 8 health and 0 the overview, where 1 to 8 used to focus a panel of the grid. `m` is
  offered only where a tab shows several panels, and Escape goes back one step at a time: the search, a full view, then
  the overview. `tui.json` gains `tab` and `tabs`;
  an older engine ignores them and forgets them at its next save.

- Nothing to run for the machine-local state (wi-brain-state-safe-io). `vault/state.json` gains `"v": 1` at its
  next write, which brain 0.2.5 reads unchanged; `schedules/installed.json` and `alerts/state.json` keep their v 1
  unwritten. Each of the four files may now have a `<name>.bak` beside it, and a file that was unreadable a
  `<name>.unreadable-<stamp>`: both are safe to delete once you have looked.

- Nothing to run. Outside CI, a check that used to fail on an unknown key in `config.json`, `permissions.yaml`,
  `packs.yaml`, `projects.yaml` or a record now prints a note instead; CI (`CI` set) still fails on it. A `v` above 1
  in `config.json`, `permissions.yaml` or a record was refused before and is still refused, now with « brain
  update »; `packs.yaml`'s `v`, written but never read until now, is refused the same way.

### Changes

- **The release checklist** (wi-brain-release-checklist; spec-brain-data-compat, gate item 6). `docs/release.md` says
  every step of a release, from the version PR to the pin. CI's new `release-check` job (`installer/release_check.py`,
  standard library only) reads the last tag on every pull request. On a version PR, it fails when a registered schema
  changed since that tag and this version's CHANGELOG section has no `### Upgrade` with something in it, and when
  the two `__version__`, the research-graph pin, the hooks' `brain_version` and both CHANGELOGs' dated sections do not
  agree: what `release-tag` used to find out only after the tag. Any other pull request passes it at once. An Unreleased
  section now keeps its `### Upgrade` apart from its `### Changes`.

- **The cockpit's tabs** (wi-brain-tui-layout, UX-2, UX-18; spec 2026-11-03 cockpit-ux-round2 §4.0). One tab per
  question, in data (`cockpit.TABS`: key, label in English and French, question, views and their panels, count): 0
  overview, 1 queue, 2 sessions, 3 frontier, 4 milestones, 8 health (alerts on top;
  audit debt, stacks and index, and a new frame of exec times with the slowest steps). Ideas (5), lessons (6), features
  (7), resources (9) and settings (the comma) arrive with their items, and until then their key says so. The bar shows
  each tab's state in digits and signs (the queue's band now, the sessions asking `!`, the open alerts), a click on it,
  ctrl+pageup and ctrl+pagedown change tab, and its tooltips name each tab with its key and question. Under 120 columns or 30 rows the bar is reduced to its
  numbers, the active tab named, the grid is not offered and the health frames stack. A tab keeps its panels' cursor and
  scroll: they are the same widgets, laid out again. `v` or a click in the toolbar changes the view; the toolbar says
  the tab's question and holds an `[i]`; the global bar says the last change and the next probe. The last tab and each
  tab's view are kept in `tui.json`. `brain tui --tab NAME` starts there, and with `--once` or `--plain` prints that
  tab's panels alone.

- **The cockpit's column chooser and palette** (wi-brain-tui-layout; spec cockpit-ux §4.4). `C` chooses a table's columns
  (`cockpit.columns`, `brain.tui_palette`): shown or hidden, their order, and the longest its title may be, the rest in
  the detail; the sessions also offer Cost, App id, Id and Branch (`EXTRA_COLUMNS`), the Cost column sorting by cost. They
  are kept in `tui.json`'s `columns`, which an older engine ignores and forgets at its next save. A state's colour follows its word wherever it is
  placed. The palette (`ctrl+p`, `cockpit.palette`) gains an entry for each tab and view, project, sort, filter and table's
  columns, and « Reset the views », which keeps the project, the theme and the timezone.

- **The cockpit's detail beside the list** (wi-brain-tui-layout, UX-20; spec cockpit-ux-round2 §4.0.2). From 140 columns,
  on a tab that is one list (`cockpit.detail_beside`), a row's detail sits right of the list and follows the cursor
  (`brain.tui_side`): it is read once the cursor rests, in a worker thread, and remembered per row until its panel changes,
  so an arrow held down reads nothing. Enter gives it the focus, Escape gives it back, `o` opens a link from it, and `a`, `d`
  and `A` work from the list too, after the same confirmation. Narrower, or on a tab of several panels, Enter opens it
  over them as before.

- **The cockpit's overview: one card per tab** (wi-brain-tui-layout, UX-19; spec cockpit-ux-round2 §4.0.3). The overview
  opens on its cards (`cockpit.cards`, each tab declaring its own): the queue's band now, the sessions asking, the nearest
  milestones, what can start, the open alerts, worst first across the projects, and the audit. Enter or a click opens
  the tab, already filtered as the card says, its search cleared, by a filter that is never saved and goes when the tab
  is left (the filters dialog makes it the owner's); the arrows move between them, and they take one column on a narrow terminal. The grid and the digest are its other views
  (`v`). `brain tui --once --tab overview` prints the cards. In the digest view the frame no longer repeats its title on
  each project and above the digest (L9); in the grid, open alerts take a whole row (L11). A key now moves the focus at
  once, so `1` then Enter opens the queue's row, not the previous tab's. A table's cell is text, never markup: a title
  like « Move [/docs] out » crashed the cockpit, and « [blocking] » vanished from the queue's Id column.

- **A public-check stamp is valid only under the key it was made with** (wi-brain-public-stamp-binding,
  spec-brain-data-compat N2 and finding 11; `docs/formats.md`, « Public-check stamps »). The stamp of a green `brain
  check --public --history` now carries `v` 2 and a `key`: the engine version, the sha256 of config.json's public
  deny, allow, patterns and refuse, and whether gitleaks read the history. The push guard refuses a stamp whose key
  differs from now's (another engine, rules changed since, gitleaks gained or lost), an old-format or unreadable one,
  naming why and the fix, « rerun brain check --public --history ». A check with no commit to read keys gitleaks by
  its presence on the PATH; a gitleaks on the PATH that fails stamps nothing (exit 1, « fix gitleaks or take it off
  the PATH »), since the guard would refuse that stamp; a stamp is written atomically; a newer brain's stamp, a
  nested or unreadable one, or any surprise while reading it refuses the push instead of letting it through.

- **`brain update` moves the pin where no review step exists** (wi-brain-update-moves-pin, spec-brain-data-compat
  COMPAT-5). For a brain whose `config.json` declares no `engine.installer` (one from `brain init`), the plan's last
  steps write the new tag into `engine.pin` (the file's other keys, their order and its indent kept; written
  atomically), commit `config.json` alone (« brain update: engine.pin vX -> vY »), then run `brain sync` with the new
  engine, on the owner's `y` or `--yes`. With the latest engine already in the brain's venv and the pin behind it, the
  plan moves the pin alone. The pin never moves backwards, nor to or from a pin that is not a release tag, nor for an
  editable install; a `config.json` with changes not committed or not tracked, or a brain that is not a git repo or
  is on a detached HEAD, is left as it is (exit 1, with what to do by hand); the commit lands on the current branch,
  never pushed. From a Claude Code session the command refuses, as before, and says to run it in
  the owner's terminal. A brain that declares its installer keeps the reviewed pin PR, shown and never done. The plan's
  `--json` gains `pin.move` (`"write"` or `"pr"`).

- **The cockpit's empty, error and offline states** (wi-brain-tui-states; spec 2026-11-02 cockpit-ux §4.10). An
  empty table shows one line that says why (`cockpit.why_empty`): a filter or the search hides N rows, and the key
  that changes it; nothing in the scope, the owner named; a project not on this machine. A panel not probed yet shows
  the probe's countdown, then its progress project by project (`probe_wait`). `Cockpit.refresh` no longer raises: a
  failed read keeps its panels' content, its error and the data's time go to the snapshot (`errors`, `panel_at`) and
  the panel's frame, the TUI notifies it once, and it is read again at the next tick, a probed panel at the next
  probe (before, a failed graph read waited for the next file change). `--once` and `--json` print a failed read on
  stderr and exit 1 (they used to raise); `--detail` names it when it finds no row. A stack or code index repo not OK
  names its last OK measure. The project selector greys a registered project this machine lacks; `brain tui --all` without a
  registry shows the folder's project instead of exiting. `brain tui --json` gains `errors`, `panel_at`, `probing`
  and `registry`.

- **The cockpit's queue sorts by score** (wi-brain-tui-queue-sort-score). The queue panel's `score` sort ranks by
  the score alone, across the bands: the highest first (an entry without a score last), then what it unblocks, then
  the oldest. It is the second sort of `s`, a click on the Score column, `brain tui --sort queue:score`, and a view
  `tui.json` remembers (a saved sort a panel does not know still falls back to its default). The default stays by
  band, the owner's order, then the score. `brain tui --help` now lists every panel's sorts from the code.

- **Machine-local state is never reset and saved over** (wi-brain-state-safe-io, spec-brain-data-compat N4;
  `docs/formats.md`, « Machine-local state »). `brain.stateio` loads and saves a truth-local file: a file that is not
  JSON, not an object or not its expected shape is set aside as `<name>.unreadable-<stamp>`, never replaced by `{}`
  and saved; a `v` above the engine's makes it read-only (« written by a newer brain: brain update »); every write
  backs up to `<name>.bak` beside the file (a secret is never copied), then writes atomically, synced. It now carries
  `schedules/installed.json` (`brain schedule install --apply` refuses a newer record), `alerts/state.json` (the
  notify pass sends nothing rather than send again each pass), `vault/state.json` (gains a `v`; a non-object no
  longer crashes `brain vault`; `seal`, `canary` and `drill` refuse a newer state before any work; the one-way drill
  migration backs up first) and `usage/sessions.json` (a newer ledger is updated in memory, never saved). The 17
  `return {}` readers are classified in the same page; the rest of the truth-local ones follow. Only a command that
  writes a file sets it aside (`brain status` and the cockpit move nothing); `brain vault reseal --apply` refuses a
  newer state before resealing; a backup that fails (a locked `.bak`) is said and the write goes on.

- **The upgrade test, on every pull request** (wi-brain-upgrade-test; spec-brain-data-compat N8, COMPAT-2 and
  COMPAT-3). `installer/stranger_test.py --upgrade-from TAG|DIR`: the tag writes every registered format into a new
  brain (a decision, an AR, an SR, `permissions.yaml`, its exec events; a format with fixtures and no place in the
  test fails it), then this engine is installed over it and runs strict: the store plan, `brain sync`, `brain check`,
  `brain record check` and the Lite scenario. Then the rollback: the `newer` fixtures' additive keys laid over the
  brain, a canary and a drill on record, the tag installed back, and its check, record check, permissions check,
  vault status (the drill shown), `brain perf` and a newer template's plan run in read mode; a tag with the read mode
  must pass them, 0.2.5 may only refuse the newer keys. Then this engine again makes the same reads, all passing. No
  file of the brain or of the vault may change and the ledgers may only grow, over the whole round trip; after each
  install, `direct_url.json` must name the engine meant. CI's new `compat-prev` job (Windows, pull requests) runs it
  from the last tag (none found fails it) and uploads its report. The stranger test's exit code is 1, not 2, when a
  step fails after a good first install. `docs/formats.md`.
- **The public and secrets checks fail closed** (wi-brain-guards-fail-closed, COMPAT-4; the 2026-11-04 REVERSAL of
  the guards' internal-error policy, for these checks only). A new check, `public:config`, refuses every `git commit`
  and `git push` while `brain.config.unexpected` finds the configuration unexpected: `config.json` unreadable or not
  an object, `public` or one of its keys (`repos`, `deny`, `allow`, `patterns`, `refuse`) of another type, a `v` that
  is not a whole number or is above the engine's, `$BRAIN_CONFIG` naming no file, or no `config.json` found although `$BRAIN_PERSONAL` or `personal.json` names a personal brain. An unknown key never refuses. Each
  reason names its fix (`brain config --check`, `brain update`, `install.ps1 -Apply`). `guard.sh` refuses a shell
  command naming git and commit or push when it finds no Python, or the one it finds cannot import brain (« the
  guards cannot run »); before, it let every call through in silence. The SessionStart health says both (`health.py`
  through `brain.stacks.hook_main`, `health.sh` when no Python can run it). `BRAIN_GUARD_ALLOW=public:config` lifts
  the Python check. `config.json` is now read with or without a UTF-8 BOM (Windows PowerShell 5.1 writes one), as
  the installer reads it. `health.sh` now tries guard.sh's interpreters in guard.sh's order (`$BRAIN_PYTHON` first),
  so what it says of the guards is what they run on. `docs/guards.md`.
- **Remote Control's three exceptions** (wi-brain-guard-rc-archive; the owner's ADRs of 2026-11-04). The
  session-settings guard lets the desktop app's `set_remote_control` through in exactly three cases, each checked
  from the app's own session files and the hand-over notes: off on a finished (idle) session the caller started,
  before archiving it; at a handover between Brain coordinators, on for the coordinator the caller started to succeed
  it, and off on the caller itself once that successor is detached, both once the caller's hand-over note (a `*.md`
  in `<BRAIN_HOME>/handover/` whose first app id is the caller's, under 6 h old) exists. A coordinator is marked by
  the name its starter gave it (`coordinator-g`), never by its title, and must itself have been started by one. Each
  pass is logged in the guards ledger (`"decision": "allowed"`, its `case`), and a pass the ledger cannot take is
  refused; anything the guard cannot read is a refusal, and an error in the guard now refuses a session-settings call
  instead of letting it through. `set_session_permission_mode` and the app's settings stay refused, and
  `BRAIN_GUARD_ALLOW` still lifts nothing. `brain.sessions` reads the app's `lineageDetached` (`detached`). Acts once
  the engine is installed (`install.ps1 -Apply`). `docs/guards.md`.
- **Tolerant readers, strict writers** (wi-brain-tolerant-reader, COMPAT-1's gate; `docs/formats.md`). The schema
  validator gains two modes. Read mode keeps a field it does not know (a newer brain's additive one) and reports it;
  strict mode, for every write and for the checks in CI (`CI` set, or `BRAIN_STRICT=1`), refuses it. A `v` above the
  engine's is refused in both: « `<file>`: v2 is written by brain > 0.2.5, which reads v1: brain update ». It covers
  the five schemas (DDR, SR, AR, event, config.json), `permissions.yaml` (an allow rule with an unknown key is left
  out in read mode, since the key may narrow it), `packs.yaml`, the template manifest (its `engine:` range is checked
  before its keys, so a newer template says « it needs brain >=X ») and `projects.yaml` (`KEYS`, `REPO_KEYS`). A DDR
  or SR rewrite, even one rebuilt afresh (`--replace`, `brain record backfill --update`), puts back the unknown fields
  of the file it replaces and never replaces one a newer brain wrote (backfill counts it `sr-refused`). AR lines
  are parsed one by one: a broken line is an error of `brain record check`, a newer brain's line (a higher `v`, an
  unknown kind) is skipped and counted, and neither stops `brain sync`. Fixtures under `tests/fixtures/formats/`: an
  older and a newer file per format, round-tripped without loss.
- **The validator enforces `maximum`** (wi-brain-schema-keywords). `config.json` `usage.guard` `critical: 950` no
  longer passes and silently turns the governor's refusal off. `brain.schema` refuses a schema that uses a keyword it
  does not implement (or `if`/`then` outside an `allOf` entry of their own, `items` as a list), and a test fails on
  one.
- **The answers' lane on the question tool's real shapes** (wi-brain-capture-multiselect,
  wi-brain-capture-unanswered). The tool returns a multiple choice as a list of labels: the capture of an ad-hoc
  question raised a TypeError and the whole tool call was lost (`ledger/errors.log`). `capture.ddr_from_question` and
  `answers.capture` take the list (or the labels joined by `, `). When the owner sends a message instead of answering,
  the tool returns a placeholder for each question (« [User did not answer this question — they sent a message
  instead. …] »): it was captured as the owner's free text. It is now no answer: nothing is captured for a printed
  question, an ad-hoc DDR stays pending, and `brain decision answer --captured` refuses, lists and retires the rows an
  older engine wrote, `--again` included. A test fixture holds both tool results, copied from real transcripts and
  redacted.
- **The answers' lane, review of #19** (wi-brain-answers-fixes). `--captured` retires what it does not write (a new
  `retired` reason in `answer-recorded`, with each capture's `captured_at`): an older capture of a DDR whose later one
  was recorded never comes back; a capture older than the answer the DDR holds is stale, never written, `--again`
  included. An answer captured before a low-stakes deadline wins: `brain refresh` leaves such a DDR pending, and
  `--captured` replaces a default another branch took meanwhile. A label the session shortened in the tool is kept
  `unmapped` and refused, never recorded as free text. The header-and-labels match looks only at the questions this
  session's batch printed (the asked ledger now records the session). The recorded ledger is read from the month of
  the oldest capture on. The never-by-default check reads amounts with a currency sign (`40€`, `$50`), `-`/`_`
  compounds (`ssh-key`, `API_KEY`, `cron-job`), more synonyms and forms (cost, spend, sign-in, Task Scheduler,
  PyPI, settings.json, a GitHub PAT, `.env`, rotating keys), the recommendation's why and the linked ids; `brain
  check` applies it to pending DDRs only, so a word learned later never fails a decision already answered. A typed
  single-choice answer that starts with a label (« No, because… ») stays the owner's text in an ad-hoc DDR, and a
  joined multiple choice takes the longest label. The review list shows a low-stakes DDR answered in time through
  the question tool as such, not « due now ». A stamp without a zone is UTC instead of a TypeError
  in refresh, the batch and the cockpit. `reversed` is a non-default answer after the deadline (compared as times),
  never one that took the default's option, and `--seen` clears it; `--seen` checks every id before it writes.
  Left for after the command registry (they need `cli.py`): `brain record ddr --answer` without the one-writer
  check, `defaulted --apply` writing main checkouts, `--all --seen ID`, the refresh that writes the records graph
  before taking a default, and printing the refused captures apart from the skipped ones.

- **Git's identity before the first commit** (wi-brain-install-git-identity). A fresh Git for Windows has no
  `user.name` nor `user.email`, and the first commit of `docs/install.md` stopped at « Author identity unknown ».
  `brain init --apply` now asks git, as a commit would (`git var GIT_AUTHOR_IDENT` and `GIT_COMMITTER_IDENT`, from
  the new brain's folder), whether it has an identity; when it has none, its next steps add the `git config --global`
  commands for the keys git's config lacks (the owner's name for a person, a placeholder for a team or a name a shell
  would expand: `$`, a backtick, a backslash, a quote). Nothing is printed when the commit would pass (the config, the
  `GIT_AUTHOR_*` variables, git's own guess) or git is not found. `docs/install.md` (step 3,
  Windows and Linux) and `docs/pilot.md` set the identity before the first commit.
- **The onboarding at the installed tag** (wi-brain-onboarding-tag-links). The vault runbook that `brain init` and
  `brain vault status` print points to `blob/v<the running version>`, not `blob/main`, which may be ahead of the
  engine installed. `docs/install.md` and `docs/pilot.md` say to read them at the tag installed, and now explain the
  vault that `brain init` names: data classes (`brain classes`), optional in the pilot (`vault OFF` until it is set
  up), the runbook for when it is wanted.
- **A command registry** (wi-brain-cli-registry). Each top-level command is now a module of `brain.commands`
  (`src/brain/commands/<name>.py`): its parser (`register(sub, ctx)`), its handlers (`run(args, root)`, and
  `early(args)` for what runs before a root is resolved), its place in `brain --help` (`ORDER`) and its usage lines
  (`USAGE`, `USAGE_ORDER`). `brain.cli` keeps `main` and `build_parser` as a facade: it lists the package, adds each
  module's parser and dispatches to the module, and it no longer holds an `add_parser` call. A new command is a new
  file; the README's « Adding a command » shows one. Nothing a command does or prints changed: `tests/help_dump.py`
  prints the help and the arguments of every command and subcommand (149 parsers), byte for byte the same before and
  after the move.
  - `brain audit`'s new check `cmd.registry` (ruleset 5; P1 on a production path, NEW and LEFT in the scout) flags a
    parser the `cli.py` beside a `commands/` package that lists its modules adds itself, and a module of that package
    with no `register`.
  - The inventory reads `pkgutil.iter_modules(__path__)` in a package's `__init__.py` as an import of each of its
    modules, so the audit's production closure and the tests' reach go through the registry as through an import.
  - The distribution's packages are `brain` and `brain.commands` (`pyproject.toml`): a wheel carries the registry.

## 0.2.5 — 2026-11-04

### Upgrade

From 0.2.4, in a brain that 0.2.4 (or older) initialised, in this order:

1. Move `config.json` `engine.pin` to `v0.2.5` and commit it: until then `brain sync` refuses another engine than the
   pin (the engine-skew refusal since 0.2.4).
2. Run `brain sync`: it rewrites the plugin's `guard.sh`, `health.sh` and `hooks.json`; until then `brain check`
   exits 1.
3. Add the `Lesson` node type to `notes/graph/schema.yaml` by hand, as `docs/lessons.md` shows: `brain lesson add`
   refuses until then, and the close-item retro is skipped with one line meanwhile.
4. Add `notes/modules_graph.md merge=brain` to `.gitattributes`, and the generated `notes/modules_graph.md` to
   `boundary.yaml`, by hand: `brain init` keeps the files it made earlier.
5. Restart the Claude Code sessions, so that no older bash hook from the plugin cache keeps running.

- **The four high findings of the review of the PRs merged without one** (wi-brain-fix-merged-highs).
  - `brain sessions`, the Stop snapshot, the master's watch, the cockpit and `brain check` no longer raise
    `TypeError` on a family that mixes an app child (its `createdAt`, milliseconds) with a ledger-only one (its
    SessionStart, ISO: its app file deleted, or half-written while the app rewrites it): the children sort on one
    start time in seconds (#34).
  - The third-party guard refuses a pipe continued on the next line (`curl URL |` then `sh`, `irm URL |` then
    `iex`): a newline right after `|`, `&&`, `||` or `;` keeps the operator's link (#26).
  - It refuses `iex "& { $(irm URL) }"`, `iex "$(irm URL)"` and `Invoke-Expression "..."` alike, directly or through
    `powershell -c`: PowerShell expands the string's `$( )` before `iex` runs it (#26).
  - `brain decision answer --captured` finds each DDR by its exact id on the default branch: one asked on a branch
    not merged yet is left captured and said (« not on the default branch yet »), the batch's other answers are
    recorded, and a DDR whose id merely contains the captured one is no longer answered in its place
    (`decisions.find(..., exact=True)`; #19).
- **Coverage in the CI** (wi-brain-test-coverage). The `brain` job on Windows, Python 3.12, runs the suite from
  `packages/brain` with `--cov=src --cov-context=test` and keeps the data file as the artifact `coverage-data`, which
  `brain coverage --from coverage.data --cwd packages/brain` reads (`relative_files = true` in packages/brain's
  pyproject.toml; `pytest-cov` joins the test extras). It never fails on a threshold. Docs: `docs/tests-graph.md`.

- **The schedules** (wi-brain-alerts-pass). The registry's new `schedules:` key, `{name: {command, every, at,
  at_logon, machines, timeout, enabled}}`, declares the brain commands a machine's scheduler runs, the alerts pass
  every 15 minutes and at logon first. New `brain schedule install [--apply] [--json]` (`brain.schedule`): the plan,
  then the Task Scheduler (`\Brain\<name>`, the user's interactive token, the venv's `pythonw.exe`, IgnoreNew,
  StartWhenAvailable), a systemd user timer or the user's crontab, through `bash -lc`; what this machine installed
  and no longer declares is removed (`<BRAIN_HOME>/schedules/installed.json`), a task registered by hand never.
  `brain schedule list`. The installer's new schedule step runs it (a plan line, applied by `-Apply`); `brain check
  --all` checks the entries, refusing a control character or an unbalanced quote in a command. `--apply` is refused
  from a Claude Code session, and the guards refuse `brain schedule install --apply` (owner, scheduled). A task
  already deleted by hand is removed without an error; a schedule recorded under another scheduler than this run's
  is left alone with a note; the Task Scheduler's XML is read in the OEM code page and compared with its entities
  decoded.
- **The alerts pass's dead-man** (wi-brain-alerts-pass). Each `brain alerts --notify` pass records itself (`_pass`
  in the state: when, where, the unset variables); once the pass is installed here, `brain schedule list`, `brain
  status`'s alerts row and the SessionStart health hook say SILENT when its last run (or its install, the later)
  is older than two cadences of the machine's awake time, so a boot or a wake raises no false SILENT.
  Without its channel's variable (an unset `BRAIN_NTFY_TOPIC`) a pass sends nothing, writes no notify audit line and
  says so in one line; those alerts go at the first pass that finds it. Off Windows the alerts' Task Scheduler
  folders are skipped instead of raising a `scheduler` warning.
- **Linux** (wi-brain-install-linux). The installer ran under `pwsh` 7.6 on Ubuntu 24.04 (a container): the venv, the
  `~/.local/bin` link, `brain init`, the personal brain's setup (pointer, merge driver, Lite profile, permissions), the
  Claude Code plugin, the hooks under bash and the guards on Linux paths; `docs/install.md` gains its Linux section
  from that run.
- **Tests linked by their imports, and coverage measured** (wi-brain-test-links-auto, wi-brain-test-coverage;
  TEST-1). `brain sync`'s `tested_by` edges now also go to every Python test that imports a node's module itself,
  besides brain audit's strongest evidence; a CodeRef of a symbol (`path::name`) keeps only its file's tests that
  name it (or each of its words, a `cmd_` prefix left out), or, once the store keeps a coverage summary, those whose
  test contexts ran it. Measured on this engine's brain (main d28f77c): 1,522 edges become 584 by the static rules
  (−1,026, most of which gave each `cli.py` subcommand's feature every CLI test; +88 from imports), 472 with the
  coverage summary (+143, of which 138 ran the code by the contexts); 101 test modules linked instead of 99. New
  `brain coverage [--repo R] --run [-n N] | --from DATA [--write] [--json]` (brain.testcov): the repo's pytest
  suites run under pytest-cov with `--cov-context=test`, the checkout's code first on PYTHONPATH, reduced to
  `<store>/coverage/<repo>.json` (statements, covered lines, and which test modules ran each function, read from the
  data file's SQLite tables; this engine: 90.2 % of 32,296 statements, a 346 KB summary). `brain audit`
  measures `test.coverage` (a module its tests run under 50 %, P2) and the new `feature.tests` (a have or partial
  feature whose module or script no test covers, P2), both outside the scout (ruleset 4); FEATURES.md's Tests cell
  gives each feature's coverage. A summary narrows only what it measured (version 2: every function of each file
  and every test module a context named): a symbol or a test added since, an older or context-less summary, keep
  the names rule; a data file without test contexts is refused, branch data is read from its arcs, the def and
  decorator lines count for no test, the repo's `fail_under` is off for the measure, and the trend reads today's
  summary. Docs: `docs/tests-graph.md`.
- **The module map** (wi-brain-module-map; BRIQUE-4). New `brain modules [--write] [--check] [--json]` (brain.modules):
  each open item's `props.module` and `props.modules_secondary` against the store's registry `modules.yaml`; the
  view `notes/modules_graph.md` (per brick and module: phase, status, items done and open, the secondary ones,
  the gaps, the items outside the tree), written by `brain sync`; `brain check` warns about an open item with no
  module, `none` without a reason, or a module the registry does not know. A store without a registry is not
  concerned. The view goes to the merge driver (`notes/modules_graph.md merge=brain`, in `brain init`'s
  `.gitattributes`). Docs: `docs/modules.md`.

- **The session tree** (wi-brain-session-tree; ST-1, ST-2, scale study gap 19). The SessionStart event records both
  ids, the transcript's (`CLAUDE_CODE_SESSION_ID`) and the desktop app's `local_` id (`CLAUDE_CODE_HOST_SESSION_ID`),
  and the parent, task and short name of the session's own app metadata file (`spawnedFrom`, a closed list of keys;
  nothing else is read and the app's files are never written); the token ledger's brief hash fills the parent in
  without the app. The session record gains `host_id`, `name`, `parent`, `children` and `role` (schema). New `brain
  sessions [tree [ID] | show ID [--report]] [--json]`: both ids, role (master, sub, relay, solo), parent, children
  live/started, state and context against the budget, resolving either id (a prefix of 8 or more) or the short name;
  `show` says what a message would meet (live, idle, archived). The resume pack prints both ids. The cockpit's
  sessions panel shows the short name in Session and gains the Role, Parent, Kids and Ctx (% of the budget) columns,
  the ids in the detail. `brain decision ask`, `answer`, `ack`, `archive` and the question-tool capture stamp
  `host_id` and `machine` (DDR schema); `brain check` refuses a DDR stamped on this machine with a `local_` id that
  matches no session, and warns for one stamped elsewhere or before the stamps (the 9 DDRs with a false `asked.by`).
- **The child's report** (wi-brain-child-report). The Stop hook writes `<BRAIN_HOME>/sessions/<id>.report.json`: the
  session's PRs and its branch's head, the items and DDRs it names, what it waits on, what comes next and its recap,
  read from the last wrap-up, the session record, the plan and the pending DDRs at zero token. `brain sessions tree`
  prints it under each child; `brain sessions show ID --report` prints the child's last final message in full from
  its transcript (the app cuts its end-of-turn note at 400 characters).
- **The master's watch** (wi-brain-master-watch; ST-3, ST-4, ST-10, scale study gap 17). The budget watch treats a
  session that called `start_session` as a master: its budget is its brief's, else config.json `usage.master_budget`
  (new), else the model's window (1M); its steps are 70, 80, 90 and 100 %: the room left in children (measured on the
  family, else 22k a child), then « start no new child, hand over and drain » with a draft hand-over note of the live
  children (both ids, items, state), then « drain only, compact only with no child alive », each with the cost of one
  wake. The governor expires the watch's mark at each `start_session` call and reminds a master past 80 % without
  refusing the call (ST-4); `brain alerts` raises a master past 80 % with live children (source `session`); the
  cockpit colours the master's row at each step.
- **`brain impact [--diff BASE|A..B] [--repo-dir D] [--depth N] [--json]`** (wi-brain-impact-diff): before merge,
  what a change's code carries in the graph. The symbols it touches, from the GitNexus code index (the hunks of the
  diff from the indexed commit matched to the indexed symbols' lines, the query of GitNexus's `detect_changes` sent
  through its MCP `cypher` tool, since `detect_changes` diffs GitNexus's own clone, never this checkout), and their
  callers along the CALLS edges GitNexus resolved (confidence 0.8 and up: the guesses by name left out), `--depth`
  levels (2); the CodeRefs that name them; the nodes relying on those (research_graph's reliance); then a checklist:
  features whose status may change, docs to update (`documented_in`, sections naming a changed file), ADRs (the
  current one of a superseded chain) and specs to re-read, tests to run (the modules covering the touched code, the
  `tested_by` of the relying nodes, the changed test files; one `pytest` line and the CI jobs that run them; the
  features' wider tests counted apart), open items that deliver those features, DDRs pending on them, and the
  touched symbols no CodeRef names. GitNexus's lines, counted from 0, are shifted to git's; a CodeRef whose file the
  change deletes or moves away is touched; a deleted or moved test module never reaches the `pytest` line; a
  malformed CodeRef is left out and named. Without GitNexus (down, the repo not indexed, its indexed commit not here,
  its code map failing) it works at the file level and says so: a Python symbol's CodeRef looked up by the AST of
  both sides, no caller. Docs: `docs/impact.md`.
- **`brain code-map [--json]`** (wi-brain-code-map, the code layer's design §3.7): each active CodeRef of the
  project's stores resolved to its GitNexus node (filePath, name, label: Class, Function, Method, File, or Variable
  for an assignment; a method through its class's HAS_METHOD edge) into `<BRAIN_HOME>/code-map/<project>.json`, with
  the coverage per repo (symbols with a CodeRef over all symbols, files with a CodeRef over the indexed files) and
  each CodeRef that does not resolve, with why. Exit 1 when GitNexus does not answer.
- **The vault's recipients change safely** (wi-brain-vault-rotation, its first part).
  - `brain vault recipient remove NAME`: a plan, then `--write`. It refuses to leave a store with fewer than two
    distinct keys or with no recovery key, each store on its own (a tenant's or a scope's key does not stand for the
    owner's stores), to remove the only recovery key, and to remove a recipient that `vault.tenants` or a scope still
    names. The plan lists the sealed files the removed key still opens.
  - `brain vault recipient add` refuses a declared name unless `--replace` is given (a rotation), and a key another
    name already holds. `--replace` keeps the recipient's kind (a change of kind is refused), its `classes`, `why`
    and host, and copies a new gpg key file even where the old one lies.
  - The canary and the drill prove a key, not a name: a key replaced under the same name is « never sealed » and
    « never drilled » until they run again (state.json keeps each proof's fingerprint; an older drill is tied once to
    the key its canary held).
  - `brain vault reseal [STORE...]`: the plan, then `--apply`. It seals again, to their store's current recipients,
    the sealed files whose recipients changed: it opens each with this machine's device key (its previous one during a
    rotation) or with the key the owner gives, seals it again with the same adapter, replaces the old copy, and records
    `resealed` in the manifest (written atomically). It leaves a file as it is when its store would fall under its
    floors, or would leave a recovery key for one never drilled; an unreadable manifest is that file's error.
  - `brain vault device init --rotate` replaces this machine's key and keeps the previous one in the keystore
    (`device-previous`), which still opens what was sealed to it; the name stays, and a failure puts the keystore back
    as it was. `brain vault device forget-previous` deletes the previous key once config.json declares the new key, no
    longer declares the old one, and nothing waits on a re-seal.
  - `brain vault status` lists the files to re-seal and an unfinished rotation. `brain health vault` fails while a
    removed or replaced key still opens a sealed file or a store has fewer than two distinct keys, and warns when a
    new recipient cannot open one yet or a store is sealed to no recovery key.
  - The runbook gains « Changing the recipients ».
  - YubiKey recipients, each machine's canary seen from the others and post-quantum recipients stay for later.
- **A test never reaches the real keystore or ~/.brain.** Under pytest, `keystore.backend()` refuses this machine's
  keystore unless `BRAIN_TEST_KEYSTORE` asks for it, and `paths.brain_home()` refuses the default ~/.brain: on
  2026-11-03 a test's `monkeypatch.undo()` dropped the conftest's settings and the rest of it rotated the owner's real
  device key (restored the same day; nothing was lost).

- **Lessons in the graph** (wi-brain-lessons-registry). A `Lesson` node type in `brain init`'s default schema (layer
  `lessons`, statuses open, enforced, resolved, regressed, archived; edges `learned_from`, `enforced_by`, `led_to`;
  its `trigger`, `anti_pattern` and `check` required). `brain lesson add|seen|list|rules` (also `brain lessons`):
  `add` writes the node in `nodes/lessons.yaml` and refuses one close to a known lesson (mark it `seen`, or
  `--new`); a lesson seen twice (once if severe) with no open fix, or recurring after its fix (regressed), files an
  item proposal (`priority_proposed`) linked `led_to`, or links the open item whose title is close to it;
  `brain lessons --follow` prints each lesson's lineage (learned from, led to, its PR, enforced by, recurred since
  its fix) and the friction per item by week;
  `brain lesson rules` indexes the iron rules (`Σ-NAME`, `Sigma-NAME`) of each registered repo's tracked Markdown,
  read only. `brain lint lessons [--propose]`: the open lessons a script could check (guard candidates) and those
  that say no `why_not_script`. `docs/lessons.md`.
- **The retro at each close** (wi-brain-lessons-loop). `brain retro ITEM [--record --note ...]`: the friction
  signals of the item's sessions (merges and conflicts, guard refusals from the guards ledger, failed test runs,
  waits, tokens against the estimate, the owner's minutes, pushes to its PRs after opening from the action
  records), the known lessons of the signals that fired and five questions; `--record` writes `props.retro` and
  `props.retro_notes`. `brain retro --wave W`: a wave's deep retro. The close-item procedure gains the step (2b,
  Retro), before the item is ticked and never stopping the close (`Retro: skipped (<why>)` when the store has no
  Lesson type yet or the ledger does not know the item), and a `Retro:` line in its report.
- **A brain's own data is checked by the brain, not by its tests** (wi-brain-test-split). `brain refresh` and
  `brain check` in a brain's own root (its neutral source, `source/packs.yaml`) end with the registry check `brain
  check --all` runs: the registry's keys, `config.json`'s contract, the data classes, the permission hierarchy, the
  stacks, and the ids across every registered project (a `shared_ids` waiver names an id another project holds).
  That check now also renders each bundle the engine ships with the components the registry declares and refuses
  what `brain bundle apply` would (a service without a component, a component without a service), a component whose
  tier class is not `service`, and a stack whose `bundle:` the engine does not ship. A project whose stacks file sits
  in a root this machine does not hold is left out of the stacks with a warning (`stacks.uncloned`), so the verdict
  no longer depends on which repos are cloned here. A brain's repository no longer needs a pytest suite over its own
  graph, records and rendered files: the engine's tests run on fixtures only.

- **What the lessons asked for** (wi-brain-merge-stale-main, wi-brain-guard-public-commit,
  wi-brain-guard-public-chain, wi-brain-guard-heredoc-backslash). `brain merge-check [--base REF] [--no-fetch]
  [--worktree] [--path P] [--json]`: after a merge of main into a branch, a remote base fetched again and, against
  the merge base of main and the branch before the merge, nothing main brought lost (its lines in the journals,
  decision logs, edge files and CHANGELOGs, compared as content; the fields it changed on the graph's nodes; its
  nodes, unless the branch removed them); exit 1 when behind or lost. The public guard gains its `commit` check: in
  a checkout whose branch pushes to a public repo, a commit whose added lines hold a denied
  term, an e-mail address, a home folder or a public.patterns match is refused at the commit, not at the push. Its
  push refusal says to split a `brain check --public ... && git push` call. On Windows, a Bash heredoc holding a
  doubled backslash that writes a file or feeds an interpreter gets a warning in the session's context (never a
  refusal), recorded in the guards ledger as `heredoc:backslash`. `docs/guards.md`, `docs/merge-driver.md`; the
  close-item procedure names `brain merge-check` after a merge of the base.
- **The tests run in parallel** (wi-brain-test-speed, TEST-1). `pytest packages/brain -n auto` (pytest-xdist, now in
  the `test` extra) runs one worker per core; the CI's Windows and Linux jobs do. A test's git repository is a copy of
  a template made once per worker (`conftest.git_init`, behind the `git_repo` and `make_repo` fixtures and every test
  that ran `git init`): 24 ms instead of 329 ms on Windows (47 ms instead of 580 ms for `git_repo`, which copies its
  committed template); the branches guard's tests copy their two repositories, made once per module (84 s to 14 s).
  The test that calls the real docker client is marked `docker` and runs apart, on one process (`-m docker`).
  Measured: on a 16-core Windows machine, 885 s on one process to 165-183 s with `-n auto`; on the CI's Windows
  runners (4 workers), 386-391 s to 173-191 s; on its Linux runner, 42 s to 34 s.
- `brain bundle`'s `docker compose config` no longer crashes when docker compose, killed at its timeout, leaves a
  child holding its scratch folder on Windows (Python 3.10's `TemporaryDirectory` recursed until `RecursionError`):
  docker compose runs from outside the folder (the file given with `-f`), the folder goes by `shutil.rmtree` with its
  errors ignored, and the problem is said (« no answer »).

## 0.2.4 — 2026-11-03

- **A session never installs or runs a third-party kit** (wi-brain-guard-third-party, EXT-6). The new `third-party`
  guard refuses a download fed to a shell or an interpreter (`curl ... | sh`, `wget -qO- ... | bash`, `curl ... |
  python3 -`, `bash <(curl ...)`, `source <(curl ...)`, `sh -c "$(curl ...)"`, `eval "$(curl ...)"`, `iwr ... | iex`,
  `iex (irm ...)`, a WebClient's `DownloadString` to `iex`), `claude plugin install` and `claude plugin marketplace
  add` from outside the owner's list (config.json `adapters.claude.sources`, new; the brain's own marketplace, source
  and folder always pass) and `npx skills add` (also `bunx`, `pnpm dlx`), through wrappers, launchers, nested shells,
  ssh and the Terminal panel. Each refusal is an action for the owner's queue with the call's exact command (`brain
  queue add --kind action --guard <ref>`). `segments()` records what joins its segments (a pipe, a statement, a
  process substitution), so a download to a file then a script with its own stdin passes: replayed on 20,717 past
  commands, no refusal. guard.sh's pre-filter starts Python for `claude plugin` and `skills add`.
- **No conflict marker reaches a commit or a store** (wi-brain-guard-conflict-markers). The new `markers` guard
  refuses a `git commit` (or `merge|rebase|cherry-pick|revert|am --continue`) whose staged lines, commit `-a`'s or an
  earlier `git add`'s, add `<<<<<<< `, `||||||| `, `>>>>>>> ` or a bare `=======`, with the file and line; `brain
  check` fails first on a store, journal, decision log or record file that holds one (brain.markers). A setext
  heading in Markdown and a file under a `fixtures` folder pass.
- **The shared files merge by themselves** (wi-brain-generated-merge). `brain merge-driver run %O %A %B %P %L` is a
  local git merge driver for the paths `.gitattributes` gives `merge=brain`, which `brain init` now writes: a
  generated view (``GENERATED by` `` in its first lines, or `_generated_*`) keeps one side, the default branch's when
  one side is its version, and is marked for `brain refresh`, which clears the mark once it passes (`brain check`
  and `brain merge-driver status` name the marked views); `journal.md` and `decisions.md` are unioned, the new dated
  entries in date order, a new entry dated before an old one left as a conflict; `edges/*.yaml` and a CHANGELOG's
  Unreleased section are unioned (a subsection both sides opened becomes one); the other graph YAML is merged entry
  by entry by id (an entry both sides changed, key by key, as `brain item set` writes it); a dated CHANGELOG
  without an Unreleased section is a log, newest first when written so; anything else, and any failure, falls back to `git merge-file`, so a file never loses its markers.
  `brain merge-driver install [--apply]` defines it in a repo's git config, and the installer's new `merge` step runs
  it for the personal brain with the launcher on PATH. `brain merge-driver replay` merges a repo's past merges again
  with `git merge-tree`, as text then with the driver. Docs: `docs/merge-driver.md`.
- **`brain collisions [--all] [--frontier] [--json]`** (wi-brain-collisions): the files each open branch and worktree
  of the project's repos changes (against the default branch, uncommitted changes included, the merge driver's files
  apart), crossed with each startable item's predicted surface (its features' CodeRefs, its module's, the files it
  names; `brain.collisions.SURFACE_HOOKS` for a predictor): the items that can start now, those that wait on a
  branch and its session, those with no known surface.
- **`brain brief ITEM`** (wi-brain-brief-generate): a sub-session's brief from the graph: the item and its props, its
  subgraph, its collisions, the task class's model and effort and the budget (config.json `brief.classes`, a new
  key), the cost estimate, the coordinator's app session id (`--coordinator`, else `$CLAUDE_CODE_HOST_SESSION_ID`),
  the shared notes folder, how to start from the default branch, and the definition of done and the never-list read
  from the owner's rules (`brief.done`, `brief.never`), never written in the engine. The generic template's rules gain
  a « Never » section.

- **The recovery key is typed hidden, and Enter is enough.** `brain vault drill` and `brain vault open --identity -`
  asked age to read the key from the terminal: after Enter, age kept waiting for the end of input (Ctrl+Z alone on a
  line on Windows, Ctrl+D elsewhere), which a terminal may swallow, and timed out after 300 s; the key showed on the
  screen and stayed in the scrollback. The brain now asks for it like a password (`vault.ask_key`: no echo, Enter
  ends it), checks that it is an age identity line and hands it to age on its stdin; it is never written, and a wrong
  line, nothing or Ctrl+C opens nothing. A stdin that is not a terminal gives its first line. gpg still reads its key
  block itself, and its prompt now says how the console ends the input. age missing from a terminal opened before
  its install says to open a new one, and a failure of age names its error, not the « report unexpected or unhelpful
  errors » line it prints last.
- **Structure signals in the scout** (wi-brain-audit-structure; EXT-4, EXT-5). `brain audit --diff` measures the
  shape a change gives the code, from the two trees it already reads, at zero token (`brain.structure`):
  `size.cross` (a code file taken past `max_lines`, NEW), `size.grow` (one already past it grown again, DEFER to the
  debt item), `complexity.cross` and `complexity.grow` (the same for a Python function's cyclomatic complexity,
  computed with `ast`), `dep.adr` (a dependency added to `pyproject.toml`, `requirements*.txt` or `package.json` that
  no decision log of the project names), `shortcut.marker` (a `shortcut:` comment without its ceiling, trigger and
  debt item) and `symptom.cause` (an added `type: ignore` or `noqa` comment, a skipped test, an `except` that
  swallows everything, a sleep, a retry or a longer timeout, with no `Root cause:` line). `--pr-body FILE` gives the
  PR body; it and the range's commit messages are read for `Root cause:` and `Justified: <unit>: <reason>` lines,
  which turn a NEW structure line into `justified` (shown, never blocking). The thresholds are `projects.yaml`
  `audit: {max_lines, complexity}` (default 1000 and 15); the JSON gains `justified` and `structure`.
- **The engine against its pin** (wi-brain-engine-version-skew). `brain check` warns when the running brain or
  research-graph is not `config.json` `engine.pin` (ahead, behind, or the pin's version from another git revision or
  a folder not at the tag: a dev engine, read from the distribution's `direct_url.json`); `brain sync`, `brain
  refresh` and `brain render --write` refuse to write then, unless `--force` (new on sync and refresh; render's also
  replaces foreign files). The refusal ends with the way out in one line: after `brain update`, the tag to set as
  `engine.pin` in the brain's `config.json` and commit; for a dev engine, run the pinned one. A brain with no pin, or a
  pin that is not a release tag, is not compared (`brain.skew`). The upgrade steps of `docs/install.md` and
  `docs/pilot.md` now move the pin before `brain sync`.
- **The cockpit knows its version and offers updates** (wi-brain-tui-update-check, ADR UPD-1 to UPD-3). The title
  bar of `brain tui` always shows the installed version (the text view's header too). Once the screen is drawn, a
  worker reads the release tags of the engine's public repo (`config.json` `engine.repo`, else RoJLD/brain) with
  `git ls-remote`, no token, no credential helper, no prompt; the answer is kept 24 h in `<BRAIN_HOME>/update.json`,
  and offline it says nothing. When a newer tag is out the title reads « brain 0.2.3 · 0.2.4 available » and `u`
  opens `brain update`'s plan in the cockpit's confirmation, run on `y` only.
- **The cockpit applies the brain's installer and relaunches itself** (wi-brain-tui-apply-reload, ADR INST-1 to
  INST-3). A brain declares its own installer in `config.json` `engine.installer` (a path from its root, run without
  arguments for its plan and with `-Apply` to install the engine at the pin; `brain config --check` reports a missing
  file); the engine names none. When the installed engine lags `engine.pin` (a pin PR merged, `-Apply` not run yet)
  and the brain declares one, the title bar reads « brain 0.2.1 · pin v0.2.3: -Apply » (no network needed) and `u`
  opens that installer's plan in the confirmation, then `-Apply` on `y` only; a brain without one (from `brain init`)
  keeps `brain update`. The install never runs inside the cockpit, which on Windows holds files pip must replace
  (PyYAML's `_yaml.pyd`): on `y` it writes `<BRAIN_HOME>/handover/cockpit-<pid>.ps1`, logs it as the owner's action
  and exits; a new console window waits for it to exit, runs the step there (its output stays, a failure says so and
  waits for Enter), then relaunches `brain tui` with the same arguments (elsewhere, an sh script in the cockpit's
  place). `brain update` from the cockpit goes the same way, and so does a queue action's `install.ps1 -Apply`
  (`A`, its `brain queue done` after it in the window). Refused in a Claude Code session's shell.
- **`brain update`**: the plan to the latest tag (the version, its CHANGELOG sections read from the tag, the tag
  installed into `<BRAIN_HOME>/venv` with pip and the `tui` extra kept, the launcher swapped into `<BRAIN_HOME>/bin`
  even while a brain runs, install.ps1's Set-Launcher in Python, and for a pinned brain the `engine.pin` to move by a
  reviewed PR, shown, never done), installed on the owner's yes only (`y` at the prompt, or `--yes`), refused in a
  Claude Code session's shell. `--check` prints the plan and installs nothing; `--json` its data. An editable install
  is left to `git pull`. The tests never read the network (conftest fakes the tags offline).
- **The pilot's settings in the docs**: `docs/install.md` says, before the first session, `BRAIN_MEMORY_SYNC=0`, the
  venv at `%USERPROFILE%\.brain\venv` or `BRAIN_PYTHON`, Git Bash's `HOME` (else `BRAIN_HOME`), telemetry off by
  default, and how to upgrade by hand from a version without `brain update`; `docs/pilot.md` how updates come during the pilot.
- **The engine times itself** (wi-brain-self-timing, the first stage of the opt-in telemetry). Every `brain`
  command and every hook writes one exec event to `<BRAIN_HOME>/ledger/engine/` (project `brain`, task
  `brain <command> [<subcommand>]` or `hook <name>`, `[bash]` for a run that never started Python, the engine's
  version, the duration from the engine's import or from the hook's first bash line, so the interpreter's start
  counts); every error a hook or a command catches through the shared sink (`capture._log_error`) or lets escape
  becomes an error event: its exception class and the engine's `module:function`, never its message. The bash fast
  paths append their own line (`hooks/common.sh`, builtins only) to their own file, apart from the locked Python
  writers. `brain perf --engine` lists the slowest commands and hooks, regressions between engine versions, the
  hooks' blocking time per week against the 1 h trigger of the PERF ADR, and the errors caught; `brain alerts`
  raises a task that caught the same exception 3 times in 24 h (`engine` source; error for a hook, warn for a
  command) on the brain's own project. The engine's events stay out of the projects' ledger files, which `brain
  alerts` and `brain status` read, and the last three months are kept. `BRAIN_SELFTIME=0` turns it off;
  `BRAIN_CAPTURE_TIMING`, which wrote decision times into `errors.log` as errors, is gone. `brain.timing` imports
  `schema`, `secretscan` and `socket` only where they are used, so a hook does not pay for them.
- **The token ledger counts the engine's sessions** (wi-brain-ledger-engine-sessions). A session that ran in a repo
  a project declares under `repos:` (the engine's checkout for a personal brain, its `.claude/worktrees/*`, a
  checkout beside it named `<repo>-wt-<name>` even once removed) is credited to that project, and a sub-session to
  the project of the item its brief names, wherever it ran; before, they landed in « other folders », so `brain
  usage`, the quota pacing and the forecast missed them (`queue.Placer`, also used by the cockpit and `brain queue`).
  A project's own root wins over another project's repo at the same place.
- **Faster hooks** (wi-brain-hook-latency, PERF-1: Python first). The launchers read their JSON with `read` instead
  of `$(cat)`, find Python with `[ -x ]` and `hash` instead of `$(command -v)` (`brain_python`, `hooks/common.sh`),
  pass the JSON as a here-string instead of a pipe, and take the plugin root from their own path: no fork before
  Python. `guard.sh` leaves git that only reads to bash (`git [-C DIR | --no-pager | -P] SUB`, SUB in
  `guards.GIT_READS`: status, log, diff, show, rev-parse, ls-files, blame...; not with `--output` or a pager option;
  any other git, `-c` or `--git-dir` still starts Python), about 30 % of the shell commands that started it.
  `paths.installed_checkout` reads its `file:` URL with `urllib.parse` (`paths.file_url_path`) and once per process:
  a guard no longer imports `urllib.request` (~50 ms). The registry and `permissions.yaml` are read through libyaml
  (`graph.load_yaml`). The exec form of the hooks (`args`, no shell) waits until it is checked on Windows.
- **Fast YAML** (wi-brain-yaml-fast-load). Every YAML read of the engine goes through one helper,
  `research_graph.yamlio` (`graph.load_yaml`, `load_yaml_file`, `load_yaml_all`): libyaml (`CSafeLoader`) when PyYAML
  has it, and a per-process memo keyed by (path, size, mtime_ns) that keeps the data pickled and hands each caller a
  fresh copy; a file written within 2 s of its read is checked against its text's digest. `graph.load_yaml_list`,
  `records.load`, the registry and every module's `safe_load` used the pure-Python parser. `paths.main_checkout`
  keeps its answers for the process (not a None). Numbers from `brain perf --engine` in the PR.
- **Releasing:** `hooks/common.sh`'s `brain_version` moves with `__version__` (a test checks it).
- **The owner's answers, one writer per batch** (wi-brain-answers-lane). Two batches of answers went wrong in two days:
  a shortened label stored as free text, and a BOM that made `--batch` write nothing. Now `brain decision batch`
  writes the questions it prints to the ledger (`asked-<month>.jsonl`), the capture hook ties each answer of the
  question tool to the DDR its question came from (by the id it carries, else its text and header, else its header
  and labels) and writes it to `answer-<month>.jsonl` with the labels as the tool returned them and the owner's notes,
  and `brain decision answer --captured` records the session's captured answers in a worktree on `claude/answers-…`,
  refreshes, opens one PR and merges it, merging main and retrying when it moved (`--retries`, `--no-merge`). `--batch`
  is strict: an inexact label is refused, naming the label it shortens, unless it is marked free text
  (`{"other": ...}`); a BOM is read, UTF-8 or UTF-16. In an agent's session, `answer` and `--batch` record only what
  that session's question tool captured: an answer relayed by a message is never recorded, it is applied and acked.
  The capture also drops the French `(Recommandé)` mark from an ad-hoc question's labels.
- **Decisions by default, then reviewed** (wi-brain-decision-default). `brain decision ask --low-stakes` gives the DDR
  a `default` (its recommendation, final 24 h later): the asking session applies it at once, provisionally; without
  an answer, `brain refresh` or `brain decision defaulted --apply` records it `by: default`, `via: default` at the
  deadline and the hooks announce it « by default ». At the ask and in `brain check`, the mark is refused for a
  decision on the owner's rules, scheduled tasks, accounts, keys, money, publication, visibility or arming.
  `brain decision defaulted` is the owner's review list (`--seen` from their terminal), with a line in the morning
  batch and the cockpit's queue panel; `answer ID <option> --again` reverses a default. The DDR schema gains
  `default` and the answer's `via: default`.

## 0.2.3 — 2026-11-03

- **`brain check` passes on a store that holds another repo's links.** Since 0.2.2, `brain sync` derives the Doc, Test
  and Workflow nodes of a project's other repos (those its CodeRefs name) into the store; their anchors are paths of
  that repo (`docs/install.md#...`), which research_graph 0.2.2 read under the store's repo, so `brain check` and
  `brain refresh` failed on every one. Such a node now says `repo: <name>` (written before its anchor), and `brain
  check` gives research_graph check each other repo's checkout (`--repo-path`, research-graph 0.2.3), found as `brain
  audit` finds it: from the project's root, else from its main checkout when the root is a worktree. A repo whose
  checkout is not on the machine is not checked (an advisory). Tested from a main checkout and from a worktree
  (`tests/test_links.py`); research-graph pinned at v0.2.3.

## 0.2.2 — 2026-11-03

- **The hooks read their JSON as UTF-8, whatever the console's codepage** (wi-brain-hook-stdin-utf8). On Windows,
  `python -I` decodes a pipe with the ANSI codepage (cp1252), so a hook got non-ASCII text as mojibake: an emoji
  before « Generated with » came out as letters, and the attribution guard let that line through; every guard read
  accents and « » wrong. The guards, the capture, the governor and the resume hook now read `sys.stdin.buffer` as
  UTF-8 with the BOM a PowerShell pipe adds dropped (`midsession.read_payload`, as the budget and midsession hooks
  already did; wi-brain-hook-stdin-bom), the memory and health hooks drain bytes, every launcher runs
  `python -X utf8 -I` (stdout in UTF-8), and the attribution pattern takes any prefix but letters. Tested from a
  cp1252 stdin and through `guard.sh` with raw UTF-8 (`tests/test_hook_stdin.py`).

- **The suite is green on Linux.** Three places misread Windows shapes off Windows: a PowerShell word's backslash is
  now a path separator wherever `os.path` reads only slashes (`guards.BACKSLASH_SEP`), as PowerShell reads it, so
  `Set-Content {lab}\x` is seen in the production checkout; a `cmd /c` option is slashes and a name without a
  separator (`guards.CMD_OPTION`: `/c`, `//J`, `/XD`), so a Unix absolute path is a target, not an option; and
  `detail.preview` finds `.\install.ps1` by its last part on either separator. The 26 advisory `brain-linux` failures
  of main go away.
- **The Terminal panel meets the shell guards** (wi-brain-guard-terminal-tool). A command that the desktop app's
  `run_in_terminal` types into the owner's Terminal panel ran outside every guard: production checkouts, the owner's
  own actions (`brain usage allow` included), power, attribution, secrets, public pushes and branch names. A
  PreToolUse matcher on `mcp__*terminal__run_in_terminal` now judges it as a shell call (`guard.sh shell`):
  PowerShell on Windows, the panel's shell there, else bash, in the tab's `cwd`, else the session's folder.
- **A brain fresh from `brain init` passes `brain check --all`.** It failed at once with « config.json declares no
  data classes ». A template's `template.yaml` gains `classes`, its own stores, checked when the template loads. The
  generic template classes `memory/` and `records/ddr/` confidential, opted in to `cloud-model`, with a waiver on
  `git-private` until encrypted git is adopted. `init` writes config.json's `classes` block: the template's stores,
  then the engine's machine stores (sealed), then a private catch-all. Its next steps name `brain classes`,
  `brain vault status` and the vault's runbook.
- **The vault's runbook ships with the engine** (`docs/vault.md`): the classes, the owner's steps once per machine,
  the daily canary as a scheduled task for Windows, macOS and Linux, the drill, a lost key. `brain vault status` links
  it. An empty `.gitkeep` holds no data for the classes check.
- **The Business Source License 1.1 from this version** (wi-brain-engine-license). The brain package leaves the MIT
  License: `LICENSE` (BSL 1.1 and its parameters) and `NOTICE` (the credit to keep) sit in `packages/brain`, and
  `pyproject.toml` declares `license = "BUSL-1.1"` and `license-files` (PEP 639: building the package needs setuptools
  77 or later). The Additional Use Grant allows any use, modification and running for your own work and reuse in your
  own products, with a visible credit to Brain and its author and the NOTICE kept; offering it to third parties as a
  hosted or managed service needs a commercial licence. Each version changes to the Apache License 2.0 four years after
  its release. 0.2.0 and 0.2.1 stay under the MIT License, and so does research-graph. The READMEs and
  `docs/pilot.md` say it. Tested (`tests/test_license.py`).
- **The links of a project's other repos** (`brain.links`). A store's CodeRefs may name another registered repo of
  its project (an engine whose code a personal brain describes, say). `brain sync` now also derives that repo's Doc,
  Test and Workflow nodes into the store's `_generated_links.yaml`, from its committed state (the commit `brain audit`
  reads), with the `tested_by` and `documented_in` edges from the nodes that stand for its code: the files of their
  CodeRefs, and a Hook's scripts found there by their `hooks/<name>` (the store's repo renders them from that repo). A
  Skill, a Plugin and the Spec anchors stay the store's repo's. A repo whose checkout is not on the machine is left out,
  and `brain sync` says so. `brain audit` measures `doc.links` and `test.links` of such a repo against that store
  (until now: "no store of its own to hold the links"). A repo no CodeRef names is not derived, so a project's
  production checkouts add nothing.
- Fixed: `code_index:` entries resolve like `repos:` (`projects._resolve_root`): from a project rooted in a worktree, a
  sibling of the main checkout (`../brain`) is found there, not looked for beside the worktree.
- `brain.capture` is documented in the README (the capture hooks' module); `hooks/health.sh` has its end-to-end test;
  `brain lint rules` lost its fallback to a plugin's own `rules/global.md` (the package left the plugin folder).
- **`install.ps1 -Apply` replaces a running launcher.** Sessions' hooks run `brain.exe` many times a minute, and
  Windows refuses to overwrite a running image, so the last step of `-Apply` (the copy to `<BRAIN_HOME>\bin`) failed
  twice. `Set-Launcher` leaves an identical launcher alone, copies a new one beside it and swaps it in with a short
  retry, and renames a still-locked one aside (`brain.exe.old-<time>`, removed on the next run); it prints `same`,
  `copied` or `swapped`. Tested on a running image (`tests/test_installer_launcher.py`).
- **The queue in three bands, ranked by what each entry holds up** (wi-brain-queue-priority). `brain queue` scores
  each entry at zero token: the highest priority and the count of the open items and milestones it holds up, the
  critical path's slip per day of waiting and the nearest milestone (the last `brain forecast`, through
  `forecast.waiting`), a stated deadline above the count, the owner's minutes, its age and the blocking flag. Bands:
  now, this week, when you can. `--explain` shows each term; `brain queue order ID N [--band B] [--clear]` sets the
  owner's own order, which wins; `brain queue add --minutes`, and DDRs gain an optional `minutes`. `brain status`, the
  cockpit's queue panel (Band and Score columns, the band sort first and a band filter) and the zen batches show the
  bands. A denial (perm-, guard-) expires once its session is archived or gone in the desktop app.
- **The owner's display name** (wi-brain-owner-label, UX-16). `config.json` `identity.display_name`
  (`config.name_of`) names the owner in the cockpit's titles, help, confirmations and the text views; `identity.owner`
  stays the id `--by` writes. The queue's title is « {name}'s queue » or « File de {name} » (`tui.json` settings
  `lang`, or `$BRAIN_LANG`), « My queue » when no one is named, and `settings.titles` gives any panel a free title.
- Fixed: a date-typed prop (`due: 2026-11-08`) no longer breaks `brain queue`.
- Fixed: the cockpit reads `tui.json`'s settings again after two writes that share one modification time (Windows'
  coarse clock): its cache keys on the time and the size, and `save_state` clears it.
- **A session's Remote Control and permission mode are the owner's** (wi-brain-guard-session-settings). The guards
  refuse `set_remote_control` and `set_session_permission_mode` under any MCP prefix, and the app's `set_setting` for
  a Remote Control or permission key, whatever the value; the refusal names the `brain queue add --guard` command
  that queues the exact action for the owner, and goes to the guards ledger. `brain.permissions` gains the
  never-grantable category `security-settings` (an allow rule naming those tools, Remote Control or a permission
  mode is refused at every level), and `BRAIN_GUARD_ALLOW` cannot lift it, not even with `all`.
- **The usage governor** (wi-brain-usage-enforce, `brain.governor`, `hooks/governor.sh`): a PreToolUse hook on
  `start_session`, `Agent` and `Workflow` that asks the owner at the quota's WARN and refuses at CRITICAL (both quota
  windows read, the 5-hour one when a reading of it is noted), refuses a new session past the parallel sessions cap
  (config, lowered to what the week's room pays for: room / (wave hours x $ per session-hour) minus the master), a
  new brainstorm past the machine's brainstorms cap (2 by default; a project may lower it for itself, never raise
  it; a brainstorm is known by its brief's `Task class: brainstorm` or `#brainstorm`, or its title), a new session
  or workflow from 90 % of committed memory or while the newest reading is stale (on a machine that notes readings).
  config.json `usage.guard` holds the thresholds and caps; projects.yaml entries gain `usage:`. It reads cached
  state only: its decision takes under 50 ms. `brain usage guard [--json]` shows what each tool would get now;
  `brain usage allow [--hours H] [--reason TEXT]` is the owner's override, which the guards refuse to a session
  (the command and any write of its file). `CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS` stays the owner's to set
  through their installer.
- **The session record knows ultracode and the task class.** The SR gains `ultracode` (on at any time: the app's
  `ultra_effort_enter` attachment) and `task_class` (the brief's, brainstorm included).
- **`brain init` for a stranger, from a template.** `--template NAME|DIR` (default `generic`, the only one the engine
  ships): a template is data and a manifest (`template.yaml`: name, version, the engine versions it fits, title, the
  graph stores it starts, a list of `{name, store, schema}` with the main store first and only research_graph's
  default schema for now, and the files it renders with `{owner}`, `{owner_q}`, `{name}`, `{title_q}`), never code;
  the plan stays local, a list of steps a later one (the owner's repos and data store) can join; a bad manifest, an
  engine outside its range or a template missing what config.json names plans nothing. config.json records it (`template`, a new key
  of the schema). `--owner` defaults to the owner of the folder's config.json. The generic template's files moved to
  `templates/generic/`.
- **The generic store holds the records** (GT-2, wi-brain-init-records-layer). A template's `schema: default` is
  the brain's base (`templates/schemas/default.yaml`): the work, decisions and records layers, so that `brain sync`
  turns a new brain's DDRs, sessions and actions into nodes from the first sync; `research_graph init` builds the
  store, then `brain init` writes this schema in its place (a new store only).
- **Publishable by construction.** The generic template writes `boundary.yaml` (every file's side, `readiness_max: 0`,
  `src/`, `tests/` and `fixtures/` on the engine side), `fixtures/README.md`, a `README.md` and `.gitattributes` (LF:
  the hooks' shell scripts), and config.json `public` (no repo; `deny`: the owner, this machine's user and host,
  leaving out names too common to deny). `brain check` runs the boundary's check and the engine side's public scan
  wherever a boundary.yaml is (`brain.public.gate`): a file no rule classifies, or a denied term, a secret, an e-mail
  address or a home folder in what may be published, fails it from the first commit. `projects.yaml` waives the
  rendered plugin in `brain audit`, so a fresh brain carries no debt of the engine's.
- **The stranger test.** `installer/stranger_test.py` installs a tag (or, `--pre-tag`, a branch with research-graph
  from the same ref) into a fresh venv, isolated from its caller (its own home, BRAIN_HOME, Claude and git config, a
  PATH with no docker, Git's bash for the hooks on Windows), runs the Lite scenario as an invented owner and scans
  every output and file for the terms given with `--deny`; its verdict is a pilot's go. `docs/install.md` (Windows
  from zero, Linux and macOS) and `docs/pilot.md` (what to try, how to report an issue) are the tester's.

## 0.2.1 — 2026-11-03

- **A new brain gets its own Claude Code plugin.** `brain init` renders a local marketplace in the new brain: it
  writes `source/packs.yaml` (the marketplace's owner, one core pack with the engine's hooks) and config.json
  `adapters.claude` (the marketplace `brain`, the plugin `brain-core`, no `source`), then, after the store,
  `.claude-plugin/marketplace.json` and `plugins/brain-core/` by the code of `brain render --target claude --write`,
  so `brain check` passes at once; a rendered file that exists and differs is kept. The owner adds the marketplace
  once (`claude plugin marketplace add <the brain's folder>`, then `claude plugin install brain-core@brain`): a local
  marketplace's plugin is loaded in place, so its hooks are those of the installed engine, and `brain sync` renders
  them again after an upgrade. Nothing of the owner's leaves the machine, nothing is published.
## 0.2.0 — 2026-11-03

The brain command, published as this repo's second distribution, from the personal brain it was written in (a fresh
history: its code, Claude hooks, tests and installer at their targets, then the changes below).

- **The digest dates closures at any hour.** `digest.git_closures` bounds `git log` by full days at midnight and keeps
  the commits whose own day falls in the window: a bare `--since=<day>` was read at the current time of day, so a
  closure from the first day of margin showed up or not depending on the hour (failing before noon UTC).
- **Python 3.10 reads pyproject.toml.** The `tomli` backport is a dependency below 3.11, and `brain.inventory` falls
  back to it: the audit, the scout and the links measured nothing on 3.10 without `tomllib`.
- **A package of its own.** `packages/brain`: `pip install "brain @ git+https://github.com/RoJLD/brain.git@v0.2.0#subdirectory=packages/brain"`;
  it depends on `research-graph` at the same tag. The Claude hooks are package data
  (`src/brain/adapters/claude/hooks/`), copied into the owner's own plugin by `brain render --target claude`; the
  engine's narrow allow rules too (`src/brain/adapters/claude/allow-rules.txt`, read by `brain permissions`).
- **The personal brain, found from anywhere.** `$BRAIN_PERSONAL`, then the machine's pointer
  `<BRAIN_HOME>/personal.json` (`{"root": ...}`), join the places `config.json`, `projects.yaml` and `permissions.yaml`
  are looked for (after `$CLAUDE_BRAIN_DIR`; the pointer after the repo acted on, so a worktree reads its own files),
  and the repo acted on falls back to the personal brain (`brain.paths.bases`, `personal_root`). `inject-rules.sh`
  reads the pointer too; `brain config` shows it.
- **The hooks find the installed engine.** Every hook's launcher tries `$BRAIN_PYTHON`, then the brain command's venv
  (`<BRAIN_HOME>/venv`), then `python3` and `python`: a plugin folder without the package runs the installed one.
- **`brain init`**: a new personal brain from `src/brain/templates/` (config.json v1 with the engine pinned at this
  tag and the Lite tier, projects.yaml, the graph store by `research_graph init --owner`, journal, ADR log, neutral
  starter rules, CLAUDE.md, memory and records) and the machine's pointer; a plan, `--apply` writes it, nothing is
  overwritten.
- **The installer** (`installer/install.ps1`) installs the command at the tag config.json `engine.pin` names (or its
  own version without a personal brain; `-Engine` for another pip spec), takes the personal brain from `-Personal`
  (its main checkout, never a worktree), writes the pointer, and runs the Claude steps only when config.json names a
  marketplace and rules.
- **`brain check --public --history`** also reads the commits' messages (every check of a line) and their author's
  and committer's e-mail addresses (a no-reply one passes).
- Tests: the ones that read the personal brain's own files stay there; the permission tests read a neutral fixture
  (`tests/fixtures/permissions.yaml`).
