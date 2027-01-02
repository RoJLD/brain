# brain — the command

One command for a personal brain, at zero token: a person's or a team's rules, decisions, backlog, journal and
records, kept in a private git repo of their own and readable by people and by agents. This package is the engine
only: it holds no one's data. Each owner's brain is their own repo; the engine reads it through a small contract
(`config.json`, `projects.yaml`, the graph stores) and through paths it is given.

What it does, every command reading files and git, never a model:

- **records**: decisions put to the owner (DDR, `brain decision ask|answer|ack`), session and action records (SR, AR),
  captured by the hooks at zero token (`brain record`, `brain capture`);
- **backlog**: work items, milestones and specs in a `research-graph` store (`brain item add|set|close|link`,
  `brain milestone`, `brain spec`), read back without opening its files (`brain item show`, `brain items`, `brain spec
  show`: « Reading a brain » below), the plan as eras, milestones and waves (`brain wave`, `brain next`), with the
  views regenerated and checked (`brain sync`, `brain check`,
  `brain refresh`; in a brain's own root, check and refresh also run `brain check --all`'s registry check: the
  registry, `config.json`, the classes, the permissions, the stacks and the bundles they declare, the ids of every
  registered project; first, refresh fast-forwards the owner's engine clone (`config.json` `engine.clone`, else the
  registry's checkout whose remote is `engine.repo`: an `engine.clone` missing on this machine is said) with `git
  fetch` and `git merge --ff-only` when it is on its remote's default branch, clean, in no merge or rebase, and the
  remote brings no file it ignores here; otherwise it says why and leaves it as it is: never a switch, a commit, a
  reset or a stash (`--offline` or `--no-clone` skip it; each git call bounded, its process tree stopped at 60 s;
  `brain.engineclone`); then, while `config.json` `tidy.auto` is on, the default, refresh applies the merged-and-clean
  part of `brain tidy`'s plan: the stale worktrees on a merged branch, the merged local branches, never origin's, an
  unmerged branch, a dirty, locked or leased worktree, one holding files git ignores and would delete with it (a
  `.env`, data: named; `brain tidy --apply` keeps it too, `--include-ignored` removes it with them) or the current
  folder; `--no-tidy` skips it once; check's line of the stale worktrees and merged branches is read from the last
  measure, cached with its age by `brain tidy`, this tidy, the alerts pass and `brain check --hygiene`, which
  measures it now: a check runs no git scan for it and says when the line is a day old or not measured), and written
  once on the default branch after each merge by one writer (`brain views --write`;
  a branch need not commit them, the default branch's check warns of a stale one, fails under `config.json`
  `views.strict`: [`docs/views.md`](docs/views.md));
- **history**: the journal (`brain journal add`, `brain journal last`) and the decision log (`brain adr new`, `brain
  adr show`), append-only;
- **identity**: the brain's people and their public keys (`members.yaml`), and the owner's signatures of the answers
  only they may give, verified with public keys (`brain identity`: [`docs/identity.md`](docs/identity.md));
- **views**: the owner's queue (`brain queue`), the status of every project (`brain status`), a cockpit (`brain tui`,
  its title bar the installed version and a newer one when out), a resume pack for agents (`brain resume`), digests,
  usage and cost ledgers, forecasts;
- **updates**: `brain update` shows the plan to the latest engine tag and installs it on the owner's yes;
  `brain migrate` plans, then applies, the steps a format's breaking change ships (a backup first, each step
  logged, idempotent);
- **the machine**: its profile (`brain profile`, alias `brain doctor`: Lite, Default, Recommended, Custom), what runs
  for the Brain costs (`brain resources`: CPU, memory, disk, network, the sessions' processes, the containers, the
  stores, the tokens today and the quota), stacks started on demand (`brain up|down|health`; their keys: [`docs/stacks.md`](docs/stacks.md)), permissions rendered for
  Claude Code (`brain permissions`);
- **Claude Code**: the hooks and guards under `src/brain/adapters/claude/hooks/` (rules injection, capture, the
  PreToolUse guards: production checkouts, the owner's own actions, a session's Remote Control and permission mode,
  power, third-party kits, attribution, secrets, conflict markers, public pushes, branch names; the usage governor before a new session, a subagent or a
  workflow; a command a session types into the owner's Terminal panel, `run_in_terminal`, or runs with the Monitor
  tool, meets the same shell guards), which `brain render --target claude` copies into the owner's own plugin;
- **publishing**: `brain check --public` refuses anything private (the owner's denied terms, secrets, personal data
  shapes, data files, the personal graph's decision ids and titles and the other projects' ids; a public brain's own
  decisions, in a store pushed with its repo, pass, as does a denied term inside a longer public name) before a push to a public repo, and its guard holds the push until the check is green under the same engine version,
  deny rules and gitleaks as now. After an upgrade, `brain update` and the installer's `-Apply` re-check the
  registry's public checkouts with the new engine (`brain check --public --refresh`), so each one's HEAD is stamped
  again; a checkout with uncommitted work is skipped and named, and another local branch still asks its own check.

## Install

Python 3.10 or later. The command depends on PyYAML and on `research-graph` at the same tag: the graph engine
(research_graph), whose catalogue's layers serve five specialities (development, decisions, operations, research,
knowledge; the repo's root README, « Graph templates: layers »).

```bash
pip install "brain @ git+https://github.com/RoJLD/brain.git@v0.14.0#subdirectory=packages/brain"
```

On Windows, `installer/install.ps1` does it in a venv of its own (`~/.brain/venv`, `BRAIN_HOME`), puts the `brain`
launcher on the user PATH, and, for a personal brain, sets up its Claude configuration (marketplace, plugin,
permissions, memory), the machine's pointer `<BRAIN_HOME>/personal.json`, the merge driver and the schedules (below).
On Linux it runs under `pwsh` and links the command into `~/.local/bin` ([`docs/install.md`](../../docs/install.md),
Linux). It prints a plan; `-Apply` does it, and for a personal brain ends with `brain release verify`, so that the
machine's proof is this install's (the brain's own tests included, minutes; `-NoTests` leaves them out; a check that
fails is said and recorded, the install stays: [`docs/release.md`](../../docs/release.md), « Where a release stands »;
the run as JSON is the report every brick shares, [`docs/lifecycle.md`](docs/lifecycle.md)). The launcher is replaced even while a brain runs (a session's hooks call it): a new one is swapped in beside it, the old one renamed aside and removed on the next run; one still held open by an older engine's brain (`brain release apply` from it, before `wi-brain-release-apply-launcher-swap`) waits beside it as `brain.exe.new`, said `pending`, for the next `-Apply`.

```powershell
.\packages\brain\installer\install.ps1                       # the plan
.\packages\brain\installer\install.ps1 -Apply                # the command
.\packages\brain\installer\install.ps1 -Apply -Personal D:\me\brain   # and this personal brain's setup
```

Before it, on a bare Linux machine (a server, an SSH host, a container): `sh packages/brain/installer/preflight.sh`,
stage 0 of a launch, needs only a shell. It lists what the machine lacks with the command for each (one root line for the system
packages, PowerShell and `gh` in your home without sudo, each archive checked against a sha256 the script pins), prints
your gestures in order (sudo, the GitHub login, the installer, git's identity, the seat, the alerts pass), and changes
nothing; exit 0 when nothing required is missing ([`docs/launch.md`](docs/launch.md)). On a machine with no GitHub login
yet, `sh packages/brain/installer/start.sh --repo OWNER/REPO` chains its home installs, that login, your brain's
clone, the Claude login and the preflight: a plan, then `--apply` (« The first start » there).

### Uninstall

`brain uninstall` prints every trace of the brain on this machine that its store registry knows (`brain.uninstall`,
`wi-brain-uninstall-purge`); `--apply` removes them, in your own terminal (refused in a Claude Code session's shell):
the scheduled tasks this machine installed, the Claude Code plugin and its marketplace (through the `claude` CLI, or
its commands named when the CLI is not found), the launcher on the PATH (`<BRAIN_HOME>\bin` out of the user PATH; the
`~/.local/bin/brain` link elsewhere) and the engine's install stores in `BRAIN_HOME` (the venv, the slots, the tags'
clones). The venv the command runs from, and `bin` when it was started from there, are left, with the command that
removes them once it has exited (Windows holds a running program's files; close the Claude Code sessions first, whose
hooks run the command). The data stays. It names what it leaves outside `BRAIN_HOME`, with the command that removes
it: the engine's clone the install guide makes (`~/brain`, when its origin is the engine's repo; it may be a checkout
you work in, so it is never removed for you), the personal brain's merge driver (`git config --remove-section
merge.brain`), and the rules and settings the installer added to Claude Code's `settings.json`.

`--purge` adds every other entry of `BRAIN_HOME`, this machine's device key (and the previous one of a rotation not
finished) and `BRAIN_HOME` itself once empty. A derived store (a cache, an index, a view) goes; a store nothing else
keeps (format `truth-local` or `log`: the ledger, the session records, the vault, the machine's token...), a name no
store covers and the device keys are held until you confirm their recovery copy: `--confirm-recovery ledger vault
keystore`, or `all` for the registry's stores and the keys (a name no store covers is confirmed by its own name;
`brain vault seal` and `brain spool push` make a copy; the purge cannot tell that a copy elsewhere is whole, so it
asks). It refuses a `BRAIN_HOME` that is not a brain's: a filesystem root, your home or a folder above it, one that
holds Claude Code's transcripts or the personal brain, one that holds none of the engine's stores. It never touches
Claude Code's transcripts, the personal brain's repo, or a path outside `BRAIN_HOME` but the launcher's link (a store
that is a link or a junction has only its link removed). A step that fails is reported; the others still run.

```bash
brain uninstall                                        # the plan: the install
brain uninstall --purge                                # and the data: what goes, what is held
brain uninstall --purge --confirm-recovery all --apply # everything, once the recovery copies are confirmed
```

### Updates

`brain update` (since 0.2.4) reads the latest release tag of the engine's public repo (`config.json` `engine.repo`,
else RoJLD/brain) with `git ls-remote`, no token, and prints the plan: the version and its CHANGELOG sections, the
tag installed into the brain's venv (pip, the `tui` extra kept), the launcher swapped in on Windows (as the installer
does, even while a brain runs), and, for a brain that pins its engine (`config.json` `engine.pin`), the pin to move.
How it moves depends on the brain (COMPAT-5):

- **A brain without an installer of its own** (no `engine.installer`, such as one from `brain init`) has no review
  step, so the plan moves the pin itself: it writes the new tag into `engine.pin` (the file's other keys, their order
  and its indent kept), commits `config.json` alone in the brain's repo (« brain update: engine.pin vX -> vY »), then
  runs `brain sync` with the new engine. When the brain's venv already holds the latest tag and the pin lags it (an
  update made before this), the plan moves the pin alone. It moves the pin backwards only with `--to`
  (below), and never to or from a pin that is not a release tag, nor for an editable install; a `config.json` with changes not committed or not tracked, a
  brain that is not a git repo or is on a detached HEAD, is left as it is and the plan says what to do by hand. The
  commit lands on the brain's current branch, never pushed. The plan's `--json` says so in
  `pin.move`: `"write"`.
- **A brain that declares its installer** keeps the reviewed PR: the pin to move is shown, never done
  (`pin.move`: `"pr"`).

It runs only on the owner's yes: `y` at its prompt, or `--yes`; never from a Claude Code session's shell, which is
told to run it in the owner's own terminal. `brain update --check` prints the plan and changes nothing; `--json`
gives its data. A checkout installed editable is not updated by pip (`git pull` there).

A long CHANGELOG is shown in short, with the link to it whole: each version, what its upgrade asks, how many entries
the rest holds. In a brain with no commit yet, the pin is written and left to the first commit. The files `brain sync`
wrote are named, for you to look at and commit.

**Blue-green** (`brain.slots`, wi-brain-update-blue-green): the new version is installed **beside** the running one,
in a venv of its own, `<BRAIN_HOME>/venvs/vX.Y.Z`, made from the interpreter the active venv was made from. Before
anything the running brain uses changes, that version passes a health gate run by itself: `brain --version`,
`brain --root <the brain> doctor --quick`, and the guards letting `git status` pass. Only then `<BRAIN_HOME>/venv`
(the path the hooks, the installer and the shim read) becomes a link to the new slot (a directory junction on
Windows, a symlink elsewhere: a rename, which a running brain survives); the launcher on the PATH, which runs
`<BRAIN_HOME>/venv`'s Python, follows it. A watchdog then runs `brain --version` through the link and the launcher;
if one fails, the link goes back to the previous slot. The first such update finds `venv` a real folder and moves it, whole, into `venvs/v<its version>`, so
it stays the way back. Three slots are kept (the active one and the previous one always). A venv whose `pyvenv.cfg`
names no base interpreter is updated in place, as before. The installer is unchanged: it installs into
`<BRAIN_HOME>/venv`, the active slot.

**Back to a version kept** (`brain.goback`): `brain update --to vX.Y.Z` switches this machine to a version still in its
slots, the way back after an update that went wrong (or forward again); it downloads nothing, and `brain update --check`
names the versions kept. That version is first asked, from its slot, whether it reads this brain and this machine's
files (`brain migrate --plan`, then `brain check`): a file written in a newer format, or an error the running engine
does not find too, refuses the switch, and the plan names it. Then the update's own steps: the health gate, the link,
the watchdog, and the pin with its commit and `brain sync` (by a reviewed PR for a brain with its installer; one that
cannot be committed now refuses the whole plan). `--check`, `--yes` and `--json` mean the same, and it is the owner's
gesture too. What the later versions fixed is lost until the next `brain update`, which offers the latest again.

Before the install, the plan verifies the tag's signature (since 0.3.2, STD-3): `git verify-tag` against the
`releaser` keys of the brain's `members.yaml` (else `allowed_signers`, the file generated from them); after the
install, the commits pip recorded are checked against the one the signed tag names. The plan says
`verify   vX.Y.Z: signed by <person>`, or why not, and installs anyway unless `config.json` `engine.verify_tags` is
`true`, the owner's opt-in, which refuses an unsigned tag (`brain update --yes` then exits 1). The installer does the same
([docs/identity.md](docs/identity.md), « Signed releases »).

The cockpit (`brain tui`) runs once per machine (`<BRAIN_HOME>/locks/cockpit.lock`: a second interactive cockpit is
refused, `--once`, `--json` and `--detail` read beside it). It has one tab per question, each on its key: `0` the overview, `1` the queue, `2` the sessions,
`3` the frontier, `4` the milestones, `T` the agenda, `G` the graphs, `8` health (alerts on top; audit debt, stacks and index, and the
exec times), the comma the settings. The Graphs tab (`brain.graphtab`) lists every graph layer and external graph of
the scope as `brain graphs --json` does (`--all` when the scope is every project), read at each probe: one row per
store layer, code index repo and backend, documentation graph, and store that cannot be read, with its state, nodes,
edges, last commit and readers; a stale one in yellow, an error in red, a state it does not know as it is. Enter opens
its counts, freshness, the commands that write and regenerate it and every reader (docs/graphs.md, « In the cockpit »).
The Agenda tab (`brain.agendatab`) lists the owner's open tasks of the scope as `brain today` does (« The agenda »
below), one row each with its sphere: overdue in red, due today in yellow. Its filters show the tasks that wait, are
held or come later (`bucket`) or one sphere (`sphere`), and hide rows, never counts: its title counts every sphere, and
the project selector says after each project its tasks overdue or due today (« garden · 3 due »), global's being every
project's (« 3+ due » when a project could not be counted). A store that cannot be read is named in the title, beside
the other projects' tasks. Enter opens the task's item.
The overview shows one card per tab, what counts in it in a few lines: the band now, the tasks due, the sessions asking, the nearest
milestones, what can start, the open alerts. Enter or a click opens its tab, already filtered as the card says, whatever your
filters and search (a filter that is not saved and goes when you leave the tab); the arrows move between the cards.
Ideas (`5`) and features (`7`) arrive with their items, and until then their key says so. `9` opens the resources tab, and
`9` again the resources' detail (`brain resources`, below). The bar shows what waits in each tab, in digits and signs: « 1 Ada's queue 3 » the band now, « 2
Sessions 1! » the sessions asking, « T Agenda 3 » the tasks overdue or due today, « 8 Health 2 » the open alerts. A click on it, `ctrl+pageup` and
`ctrl+pagedown` also change tab, and Escape goes back one step at a time: the search, a full view, then the overview. A tab with several views says so in its toolbar:
`v` or a click changes it, and the overview's other views are the grid of every panel, where open alerts take a whole
row, and the digest; the health tab's other view, Impact, is `brain impact --diff` of the branch of the checkout the
cockpit runs from, read at each probe. The milestones tab's other view is its Tree, the backlog's WBS
(`brain.planviews`, `brain.tui_plan`): era › milestone › item, or with `g` era › wave › item (a carried item in the
wave it is in now); each milestone's items done out of its live items through its sub-milestones, its bar and its
p10–p90; each item's state (`●` doing, `○` todo, `⊘` blocked, `◌` deferred), priority, gates (`⧗` a DDR, `⚑` an owner's
action, `⇢` another project) and band; the done items folded under « ✓ N done », the items of no milestone (no wave)
last. On the waves axis a pending wave's open items sit in its lots, by round, as `brain wave plan` cuts them (lots
that share no file but hot ones, rounds at the caps in force), the items carried in first among the rest; each item
shows the wave it was carried from (`↩`), its PR (`props.pr`) and the live session whose report names it. On both axes
an open item then says what it waits on (`after wi-x`), its prerequisites read as `brain next` reads them
([docs/next-all.md](docs/next-all.md)); what could not be read is in the heading. `f` keeps the P0 and P1 items alone,
each lot's and group's count of what it still holds. The dates are the last `brain forecast`'s
(`<BRAIN_HOME>/forecast/<project>/latest.json`, re-read when it changes), never recomputed and UNCALIBRATED until
judged; without one, « no forecast yet: brain forecast ». `←`/`→` fold, Enter opens an item's detail or a milestone's
row in Trajectories, and the axis is kept with the tab's view. Its
third view, Trajectories, is the Gantt as bands (`brain.planbands`): one row per milestone, era and wave the same
forecast dates, sorted by its median, `▒` from p10 to p80, `░` from p80 to p90 and `█` at the median, the band stopped
at the 6-week horizon with `▸` where it goes on (no date beyond it: the order only); after it the gates (`◆` go/no-go,
`⧗` calendar, `⚙` hardware, `⇢` another project), why a milestone is not dated (its dated part's band alone), then « (no
milestone) » and the backlog's flow (no band while it grows faster than it empties), the notes wrapped rather than
cut. `[` `]` change the days a cell, `←`/`→` pan a week up to the horizon; the legacy console gets ASCII and words.
`z` or Enter on a row opens its item level, the Gantt lanes: its items (a wave's by lot, as the Tree cuts them, the
others in the order the forecast's scheduler serves them, then the undated and the done ones), each with its past bar
`━` from its first session to its done day (the forecast's `past`, from the cost ledger), its start-to-finish band
(`░` from its start's p10 to its median and from its end's p80 to its p90, `▒` between, `█` its end's median), its
est. h (a done item: its actual hours) and its `crit.`, the share of futures in which it lies on the chain that sets
the row's finish (`brain forecast --critical`); `c` marks that chain with `◆` and puts it in the heading, Enter opens
an item's detail (on the heading, the milestone's), `Z` or Escape goes back. A forecast written before model 3 keeps
no start: its finish bands alone, no `crit.`. Its fourth view, Path, is the order of the milestones (`brain.planpath`,
`brain.tui_path`, `cockpit.milestone_layers`; UX-12): no edge links two milestones by default, so an arc A ─▶ B is
derived when an item of B still waits on an item of A (both open), weighted by its pairs of items, and a declared
`brain item link B depends_on A` wins over a derived arc the other way. The ranks run left to right (rank 1 waits on no
other milestone), the milestones of a rank in parallel on their rows, each with its items done out of its live items
and its p50, « ↳ after X » for an arc over a rank; a mutual wait (a strongly connected component) is one knot
`⟦a ⇄ b⟧` to settle, `◆` marks the longest chain of p50 work (the forecast's work hours, the critical chain), and the
milestones of no arc come last. Under 120 columns it is a tree: each milestone with those that wait on it, a repeat
`↗`. `←`/`→` pick the milestone of a row, Enter opens its detail (a knot's: its pairs each way and how to settle it).
`brain milestone path [--check] [--json] [--history]` prints the same path, `--check` lists the knots (exit 1 while one
is left), `--json` is its data (`v` 1, read by the PERT and HTML views later), `--history` counts the done pairs too.
Its fifth view, Pert, is the items of
each milestone as a network (`brain milestone pert [ID] [--dot]`). The families of sessions and their workflows, the
lessons, the projects and their links, the tests, the permission rules and the machine's day have their views too, read
only while they are shown, and `w` on the milestones tab says what a change of plan would move: see
[docs/cockpit-boards.md](docs/cockpit-boards.md). The scope tree and its counts (`p`), each panel's search bar and its
tokens (`/`), the saved views (`--view NAME`, `cockpit-views.yaml`), the other brains you belong to (`--brain PATH`) and when
each thing is read: see [docs/cockpit.md](docs/cockpit.md). Its command blocks, its drawer and terminal, its themes, its
French (`--lang fr`) and its text view for a screen reader (`--changes`): see
[docs/cockpit-terminal.md](docs/cockpit-terminal.md). `--tab NAME` starts on a
tab, and with `--once` or `--plain` prints its panels alone (the overview: its cards); `--view NAME` one view of it and
`--axis` the tree's: `brain tui --once --tab milestones --view tree --axis waves`, `brain tui --once --tab milestones
--view trajectories`, and `--zoom <milestone>` its item level: `brain tui --once --tab milestones --view trajectories
--zoom wave-s7`, `brain tui --once --tab milestones --view path`.
Under 120 columns or 30 rows the bar is reduced to its numbers (`0 1 Ada's queue 3 2 3 4 T G 8`), the cards take
one column, the grid is not offered and the health frames stack. The last tab and each tab's view are kept
in `<BRAIN_HOME>/tui.json`.

The header's right end is the resources band: the CPU, the committed memory, the fullest of the Brain's drives
(BRAIN_HOME's, Temp's and the registered projects', the registry read once), the network's throughput up and down, the tokens today and the quota with its pace (« CPU 23 % · RAM 81 % · C: 64 % ·
↑12K ↓1.4M · 1.2M tok · quota 42 % 0.8x »), read by a worker every 3 s from the same sampler as `brain resources`,
without starting a program; a measure at WARN (85 %) is yellow, at CRITICAL (95 %) red, and the quota takes
`brain usage quota`'s level. Under 120 columns it keeps the CPU, the memory and the quota. A click on it, or `9` on the Resources tab, opens
the detail (its docker stats bounded to 4 s; closing it or quitting stops its read at the next step); `space`
pauses the band with the rest.

The settings tab (the comma) shows every setting with its value, the file or variable it comes from and how it changes,
page by page on its left: Cockpit, Identity, Brain, Permissions and Setup. The cockpit's own settings live in
`<BRAIN_HOME>/tui.json` and are edited there with Enter: the theme, the timezone, the language, how often the files are
checked (`refresh`) and the probes run (`probe`; `--refresh` and `--probe` win for one launch), and each panel's free
title; a wrong value is refused, an empty one sets the default back, and each change applies at once. The brain's
settings (`identity.display_name` and the owner, `$BRAIN_HOME`, the personal pointer, `config.json`, the registry, the
engine pin, the profile, the stacks, the notification routes, the code index, the scope types, `permissions.yaml`,
Claude Code's settings) are only shown with the command that changes each: Enter says it, nothing is written from
there, and a secret is named, never shown. `brain tui --once --tab settings` prints the same pages (`brain.settings`).

The Modules page (SIGMA-15) lists each module of the brain's catalogue (`brain catalogue emit`, catalogue/v1) with its
state on this machine and where it comes from (`brain mod list`: the preset, `config.json`, `profile.json`, pulled),
its cost (RAM, disk, VRAM, download), what it needs and its fallback, then the distributions. Enter on a module that
can be switched asks on or off (and off with what needs it, `--cascade`), shows `brain mod`'s plan (the dependencies
pulled, what turns on and off, its cost), then `y` writes this machine's `profile.json` (`--apply`), logged as the
owner's. Off keeps the module's data and configuration: only the profile changes. A core module is always on. Adding
or removing a distribution, uninstalling a module with a sealed archive of its data, and refusing a module the machine
cannot hold arrive later.

The Setup page holds the setup wizards (`brain.wizards`), one per row, in the order a new brain walks them: the first
run (the profile Lite, Default or Recommended), the stacks to enable, the modules, a project to add, the notification
channels (ntfy, Telegram and its chats, the routes), the permissions, the machines and their facts, the code index, a
new brain from a domain template, Claude Code's settings, the Local services and the checks. The Local services are
six optional steps, in the order they must run, for a machine where the telemetry collector runs: the machine's token
(`brain ipc token --plan`, then `--init`), the collector's token declared (`config.json ipc.require_token`, by a PR in
the personal brain: it takes effect at the bundle's apply, and it is what gives the next step's settings their
header), Claude Code's OTLP export and its `otelHeadersHelper` (`brain ipc claude-settings`: the exact lines and the
helper's export checked; `install.ps1 -Apply` writes them, never a session), the sovereign bundle (`brain bundle plan
sovereign`, then `apply`), `brain health ipc`, and Cursor's MCP server (`brain render --target cursor --home`, then
`--home --write` in the owner's terminal: `~/.cursor/mcp.json` merged once per machine); each needs the
ones before it, so stop at the first that fails. `brain init` prints the same steps among its next ones. Each wizard
is the brain's own commands,
never a hidden edit: Enter asks its choice when it has one (and the folder of a new brain, an absolute path), then
shows its exact command. A wizard that writes shows its plan already run (`brain profile set default`), and `y` runs
the apply (`... --apply`), never after a plan that failed; a wizard that reads runs its one command on `y`. Each runs
as the owner's, logged in `<BRAIN_HOME>/ledger/cockpit-<month>.jsonl`, refused in a Claude Code session's shell; the
notification and code index wizards run for the project the cockpit shows. What stays
the owner's stays a plan with its command: Claude Code's settings (`install.ps1 -Apply`, in your own terminal), a
project added to `projects.yaml` and a permission granted (a branch and a PR). A secret is never typed in the cockpit:
you set it as an environment variable (or in the system keyring), and the wizards name it, never show it.

From 140 columns, on a tab that is one list, a row's detail sits right of the list and follows the cursor: it reads
once the cursor rests, and remembers each row until its panel changes. Enter gives it the focus, where it scrolls and `o`
opens a link, and Escape gives the focus back; `a`, `d` and `A` work from the list too, each after its confirmation.
Narrower, or on a tab of several panels, Enter opens it over them.

`C` chooses the columns of the focused table: shown or hidden (space), their order (Up, Down, or `shift+up`, `shift+down`),
and the longest its title may be, the rest in the detail; the sessions also offer Cost, App id, Id and Branch. The palette
(`ctrl+p`) reaches every tab, view, project, sort, filter and table's columns without learning a key, and resets the views.
The chosen columns are kept in `<BRAIN_HOME>/tui.json`, a file of its own (`v` 1, a backup `tui.json.bak` at each save,
an atomic write): what a newer brain added to it is kept through a save, and one a newer brain wrote is shown but not
written (`brain tui` says the views are not remembered; brain update). See [docs/formats.md](docs/formats.md).

The cockpit's title bar always shows the installed version. Once the screen is drawn, it checks the tags in the
background (kept 24 h in `<BRAIN_HOME>/update.json`, silent offline) and shows « brain 0.2.3 · 0.2.4 available »
when a newer one is out; `u` then opens `brain update`'s plan in a confirmation, run on `y`.

A brain that declares its own installer in `config.json` (`"engine": {"repo": ..., "pin": "v0.2.3", "installer":
"install.ps1"}`, a path from the brain's root: its plan without arguments, `-Apply` to install the pinned engine)
gets one more signal: when the installed engine lags the pin, after a pin PR and before `-Apply`, the title bar reads
« brain 0.2.1 · pin v0.2.3: -Apply » and `u` opens that installer's plan, then `-Apply` on `y`. A brain without one,
such as one from `brain init`, keeps `brain update`. Either install runs outside the cockpit, which holds files pip
must replace on Windows: on `y` the cockpit exits, a new window waits for it, runs the install with its output in
view (a failure says so and waits for Enter), then relaunches `brain tui` with the same arguments. A queue
action's `install.ps1 -Apply`, applied with `A` in its detail, goes the same way.

A cockpit panel never stays blank without saying why. An empty table shows one line: « 7 hidden by kind action: f
changes the filters », « Nothing waits on Ada in every project », « far is not on this machine (../nowhere) ». A panel
not probed yet shows the probe's countdown (« probe in 1 min 40 (r for now) »), then its progress (« probing: acme
2/3 »). A read that fails keeps the panel's last content, with the error and the time of the data in its frame; it is
notified once and read again at the next tick (a probed panel: at the next probe). `--once` and `--json` print a
failed read on stderr and exit 1; `--detail` names it when it finds no row. A stack or a code index repo that is not
OK names its last OK measure this cockpit saw (« gitnexus DOWN (last OK 2 h ago) »). The project selector greys a
registered project this machine lacks, and `brain tui --all` without a project registry shows the folder's project
and says so.

A pinned brain runs its pinned engine. `brain check` warns when the running brain or research-graph is not
`config.json` `engine.pin`: a newer or an older version, or the pin's version from other code (another git revision,
an editable checkout or a folder that is not at the tag, or is dirty). `brain sync`, `brain refresh`,
`brain render --write` and `brain views --write` then refuse to write, since they would render the plugin's hooks,
generate the links or write the views with another engine; under `config.json` `views.strict`, so does every command
that writes one committed view (`brain audit --write`, `brain coverage --write`, `brain features render --write`,
`brain decision view --write`, `brain modules --write`). `brain update` moves the pin of a brain without an installer of its own; in a brain that declares
one, set `engine.pin` to the new tag in `config.json` and commit it by a reviewed PR; the refusal names the file and
the tag. Otherwise run the pinned
engine, or pass `--force`. A brain with no pin, or a
pin that is not a release tag, is not compared.

The local data survives an upgrade and a rollback: the engine reads tolerantly and writes strictly
([`docs/formats.md`](docs/formats.md)). A field or a key it does not know, a newer brain's, is noted and kept, and a
rewrite keeps it; a format whose `v` is above the engine's is refused with « written by brain > X: brain update ». The
checks read strictly in CI (`CI` set) or with `BRAIN_STRICT=1`, tolerantly elsewhere or with `BRAIN_STRICT=0`.

A format whose meaning changes bumps its `v` and ships a migration: `brain migrate` (the default `--plan`) reads the
brain's `config.json` and this machine's truth-local files (the cockpit's `tui.json`, the vault's state, the usage
ledger...) and lists the steps each one is pending, from which version to which, writing nothing; `brain migrate
--apply` runs them file by file: a backup first, the steps in memory, one atomic write, each step appended to
`$BRAIN_HOME/migrate/applied.jsonl`. A file's own `v` says what is pending, so a second run applies nothing; the first
failure (a step that raises, a full disk) leaves its file as it was and stops the run, and the log names each file's
backup, the way back. The readers run the same steps in memory when they load an older file, so no command ever saves
a file at a version its data does not have; a file no step reaches is behind, read-only. `config.json` is migrated in
the brain's work tree and never committed: its diff is the migration, committed once every machine of the brain runs
an engine that reads its new `v` (one with changes not committed is refused). An engine run from a source folder
refuses `--apply` on the default home unless `--dev-engine`, and `--apply` runs with `config.json` `engine.pin`'s
engine only, as `brain sync` (`--force` writes anyway). `brain update` prints the migrations pending on this
machine and applies none. No format has broken yet: the engine ships no step today
([docs/formats.md](docs/formats.md), « Migrations »).

```bash
brain migrate --plan             # the steps pending, per file: nothing written
brain migrate --apply            # run them, a backup of each file first
brain migrate --apply --json     # the run's data: each step applied, or the failure
```

### The scout

`brain audit --diff` (the scout, run by the close-item procedure) lists what the units a change touches miss: a
test, the docs, the graph links. It also measures the shape the change gives the code, at zero token: a code file
it takes past 1,000 lines and a Python function whose cyclomatic complexity it takes past 15 are NEW (fixed in the
PR, or justified); a file or a function already past its threshold that grows again is deferred to the repo's debt
item. A dependency added to a manifest (`pyproject.toml`, `requirements*.txt`, `package.json`) that no decision log
of the project names, a `shortcut:` comment without its `ceiling:`, its `trigger:` and its debt item (`wi-...`), and
a symptom fix (an added `type: ignore` or `noqa`, a skipped test, an `except` that swallows everything, a sleep, a
retry, a longer timeout) with no `Root cause:` line are NEW too. The lines `Root cause: ...` and
`Justified: <unit>: <reason>` are read from the PR body (`--pr-body FILE`, `-` for stdin) and the range's commit
messages; a justified finding is shown and never blocks. The thresholds are the project's, in `projects.yaml`:
`audit: {max_lines: 1000, complexity: 15}`. A frozen store (a brain an older engine wrote, under `tests/fixtures/stores/`
in any test folder) is data a test reads, not code or docs: the shape signals and the docs set leave it out; any
other fixture, a fake binary a test runs included, is reviewed.

The scout also reads four cheap norms in the AST of each Python file a change touches (`brain.norms`):
`norm.timeout` (a `subprocess.run`, `call`, `check_call`, `check_output` or `urlopen` without `timeout=`, a
`Popen`'s `communicate()` or `wait()` without one), `norm.encoding` (an `open()` in text mode, a `read_text()` or a
`write_text()` without `encoding=`), `norm.naive-time` (a `datetime.now()` or `today()` without a tz, or a
`utcnow()`, stored: made text by `isoformat()`, `str()` or an f-string, put in a dict or given to `json.dump`; not
once `astimezone()` or `replace(tzinfo=...)` made it aware) and `norm.secret-argv` (a token, password, secret or API
key variable, or a constant subscript such as `os.environ["GH_TOKEN"]`, in a subprocess call's command or its `env`,
or assigned to `os.environ[...]`: a secret travels by stdin or the keystore). A call that unpacks `**kwargs`, or
whose mode is not a literal, is not judged; `timeout=None` or `encoding=None` counts as none. What the change adds is
an `info` line by default (shown, never blocking), a NEW line under `config.json` `audit.norm_lints_strict: true`
(the owner's opt-in), which a `Justified: <path>: ...` line clears; the occurrences already in a touched file, or
moved into it from a file that no longer defines their function, make one DEFER line per file and norm to the repo's
debt item, fixed by batches (never blocking).

#### Format lints

Three rules keep the brain's home behind its one door (`brain.formatlint`, wi-brain-format-lint):
`format.home-path` (a path into the home built by hand outside `brain.paths`: `Path.home() / ".brain"`,
`os.path.expanduser("~/.brain...")`), `format.direct-write` (a file of the home written around `brain.stateio`: a
`write_text()`, `write_bytes()` or `open(..., "w")` on a path built from `brain_home()`, in the same function) and
`format.real-home-test` (a test reading the real home: `Path.home()`, `os.path.expanduser("~...")`; `conftest.py`,
which pins the home, is not a test). Two backends read them, each switched on by the owner in `config.json` and both
off by default: `audit.format_lints_python` (the rules in the AST, nothing to install) and
`audit.format_lints_ast_grep` (the same rules as ast-grep YAML, `brain/lints/*.yml`, run by the `ast-grep` binary at
its pinned version, 0.51.0; N/A, said, without it). Switched on, `brain audit --diff` reads them in the Python files a
change touches: an info line for an occurrence the change adds, one DEFER line per file and rule for those already
there; never blocking, and an occurrence both backends find is said once.

`brain lint formats [--repo-dir D] [--backend python|ast-grep | --compare] [--json]` runs them over a whole repo,
whatever the switches; `--compare` runs both and prints, for each, its count by rule and the time taken, then what
each finds that the other does not (one backend, or one N/A: its occurrences). The two differ by design where
ast-grep has no data flow: it flags a write in any function that calls `brain_home()` (and none at module level),
where the python backend follows the local names assigned from it in the same function (not a module constant, a
closure's name or an attribute). Both read a literal argument only, and the python backend flags a test's
`Path.home()` even after `monkeypatch.setattr(Path, "home", ...)` (a test then reads its own fake: justify it). The
ast-grep backend never reads an empty or failed scan as no finding: a refused rule, a changed CLI or a timeout makes
it N/A with ast-grep's own words; the files go in batches under the Windows command line's limit.

The binary is the owner's install, never downloaded by the engine: the `lint` extra pins it
(`pip install -e "packages/brain[lint]"` from a checkout, or in the brain's venv `pip install --only-binary :all: ast-grep-cli==0.51.0`, its
wheels `ast_grep_cli-0.51.0-py3-none-win_amd64.whl`, sha256
`be2586df4192adb60fa808bd83c4f3a46c63315f48394400f07700f9e76f4dc6`, and
`ast_grep_cli-0.51.0-py3-none-manylinux_2_28_x86_64.whl`, sha256
`17007574681fe872473850780304b3df57ca98ac575d88957972fea8c3810c26`, as PyPI publishes them; `--require-hashes` with a
requirements line `ast-grep-cli==0.51.0 --hash=sha256:<the wheel's>` checks it). `ast-grep --version` then says
0.51.0, and `brain lint formats --compare` shows what it adds.

And it reads what a change of a schema narrows (`brain.schemadiff`, wi-brain-schema-diff): a JSON Schema
(`*.schema.json`) or a graph store's `schema.yaml` whose new version refuses what the old one accepted (a property
removed, a field newly required, an enum or a type narrowed, a bound tightened, a type or a status removed). A
`schema.narrowed` line is an `info` line by default, a NEW line under `config.json` `audit.schema_diff_strict: true`,
and justified when the PR's `Compat:` line resolves it (`Compat: migration <id>` with the format's `v` bumped and its
fixture, or `Compat: breaking <adr-id>`). `brain schema diff --against <tag>` prints the same over a tag's range
([`docs/formats.md`](docs/formats.md), « The schema diff »).

Every public contract (each persisted format, the `--json` outputs a program reads, the CLI's commands and flags, the
hook files) is declared once in `brain.contracts` with its version, and `brain contracts` lists them. A change to one
moves its file in the lock folder `contracts.lock/` (`brain contracts --write`; one file per contract, the CLI's
one per command, so two PRs that change different contracts merge without a conflict), and
`brain contracts check --against <ref>`
(CI's `contracts` job) asks the PR for a `Contract: <id> v<N> adr-<id>` line naming the version it carries and the
decision ([`docs/formats.md`](docs/formats.md), « The contract registry »).

### The table of moves

When a path, a folder or a repo moves, write it once in config.json, the same day:
`"moved": {"<old prefix>": {"to": "<new prefix>", "date": "YYYY-MM-DD", "note": "..."}}` (`brain.moves`,
wi-brain-moved-paths). The checks then find what still names the old prefix, at zero token:

- `brain audit` and the scout report a doc line that names it as `doc.dead-ref`, with the new prefix to write
  (ruleset 12). The table is read from the brain whose registry the project comes from.
- `brain check`, in a brain's own root, warns of the tracked files of that root that are not docs:
  - instructions (`CLAUDE.md`, `AGENTS.md`), rules, `.claude/` agents and commands;
  - memory notes (`memory/`) and skills;
  - hooks and settings;
  - scripts (`.ps1`, `.sh`, `.cmd`, `.bat`).

  It reads no other project's files, and not the machine's own auto-memory: that is the memory lint's job, which
  reads `brain.moves` too.

How a prefix matches:

- **At the start of a path.** `engine/` is not in `tools/engine/x`, but it is in `./engine/x`.
- **To the end of a name.** `old-notes` is not in `old-notes-help` or `old-notes.md`. A prefix ending in `/` matches
  only as a folder: `kit/engine/` is not in `kit/engine.py`.
- **Slashes and case.** `/` and `\` are read alike, and case is ignored.
- **Bare names.** A bare name, such as a repo's, matches in prose too. It never matches in a CodeRef id
  (`code:<repo>:...`): the audit's `coderef.dangling` owns those.
- **History.** A line that names the new prefix outside the old one is history (« moved from X to Y ») and passes.

### Feature coverage

A shipped capability cannot miss the feature matrix (`FEATURES.md`): in a package whose `commands/` lists its own
modules (a command registry, as `brain.commands` is), each command module (not the `_` helpers) and each module
beside its `cli.py` must be named by a feature of the project's stores (check `feature.coverage`,
`brain.feature_coverage`). A feature names one when an active `implemented_by` CodeRef of it points at its file (a
symbol's CodeRef names its file), or when its title says it: `brain quiet` for a command module (each command its
`register` adds, after each console script that runs the package), `brain.stateio` for a module. `brain audit` lists
them per repo as info, never counted, in a section of their own (`feature coverage: N of M commands and modules named
by a feature; no feature names: ...`, the JSON key `feature_coverage`, a section of `notes/audit.md`). The scout makes
one the change adds a NEW line (link it, `brain features link <feature> --code <path>`: `feature.links` already
makes such a unit NEW, so nothing that passed is newly refused), and one already there that the change touches a
DEFER line to the repo's debt item; `config.json` `audit.feature_coverage_strict: true` (the owner's opt-in, default
false) makes that one a LEFT line to fix in the PR.
`--store DIR` gives the scout a worktree of the store where the change's features are linked.

### The feature matrix of each repo

Each repo of a project has its own `FEATURES.md` at its root: the features whose `repo` prop names it (`brain features
set <id> repo=<repo>` moves one), from the Feature nodes of the brain's store. `brain sync` renders the store's own
repo's; another repo's is rendered into a checkout of it, then committed there by its own PR (`brain features render
--repo <repo> --out <checkout>/FEATURES.md --write`), and `brain audit` (check `features.md`) compares each repo's
file with its own render, its fix naming the command for that repo. The store's own repo is compared exactly (`brain
sync` renders it); another repo's file, whose render is a PR of its own and which a release renders again (`brain
release prepare`), is compared with its coverage figures masked (`N % covered`): a refreshed coverage snapshot
leaves it passing, and a file that differs beyond them is P2 (behind its Feature rows, or edited by hand: the two look
alike) rather than P0. A file that is not generated,
or is a render of a kind its check does not accept, stays P0 (ruleset 14). A checkout that is a clone of a public repo (one
of its git remotes is in `config.json` `public.repos`) gets the public render: a feature's `public_title` and
`public_id` props stand for a title or an id that names the owner or a private project (`brain features set <id>
public_title="..." public_id=feat-...`; the graph keeps both, `brain features show` prints them), and only the repo's
own code, tests and docs are shown, no spec, ADR or work item of the private brain. The render warns, line by line,
about what `brain check --public` would still refuse in it. In such a clone the check (`brain audit`'s `features.md`,
`brain features render` without `--write`) accepts the full render too, which is what the file held before the
public render existed; `config.json` `features.public_strict: true` (the owner's opt-in, default false) makes it
accept the public render only. The render has no date and sorts what it lists: the same
graph gives the same file.

A feature's status comes from the merged PRs that declare it in their title or body (`feat-brain-x: have`): `brain
sync` (and `brain features sync`) reads the last merged PRs of each repo of the project and sets the status, with the
PR as evidence (`status_pr`, `status_merged`), once per PR. These stamps belong to the default branch's one writer: on
another branch, or on a detached HEAD, both commands leave the statuses as they are and say so, and `brain views --pr`
writes them after the merge (`brain views --write` too, while HEAD is at the default branch's tip). A store with no
remote takes main, else master, as the default branch; where none is found, or outside git, they are written as
before. Only a PR of a repo that delivers the feature sets it: the
repos of its CodeRefs (`implemented_by`), else its `repo` prop, else the repo that holds the store (as `FEATURES.md`
reads a feature with no `repo`); with none known, no PR sets it. A records PR of the planning repo that quotes an
engine feature's declaration sets nothing, and never replaces the engine PR's evidence. The sync never moves a status
backwards (`have` > `partial` > `planned` > `no`): a PR that declares a lower status is skipped, and lowering one is
a `brain features set`. A feature whose `status_pr` is a PR of another repo, stamped before this rule, takes again its
own repo's last PR that declares its status or a later one; with none, it is left as it is. `brain close --pr` applies
the same rule to the PR it closes with: the features it leaves are listed as `feature left: <id> (<why>)`, the JSON
key `features_left`.

`brain features link <feature> --code <path>` (`brain features add` too) makes the CodeRef in the repo that has the
file: the repo of the feature's code first, then the one that lists it (its `repo` prop, which `link` needs), then
the project's other checkouts. A file no checkout has yet (its PR still open) goes to the repo of the feature's code
(of several, the one with the most of its folders) or, for a feature with no code, to the checkout with the most of
them. When the first repo to look in is not cloned here, it takes the path unchecked. Both come with a warning that
names the CodeRef made; `code:<repo>:<path>` names the repo outright.

### The technical reference

`brain reference --write` writes `docs/reference/`: an arc42 skeleton, its twelve sections from the graph (goals and
milestones, constraints, context, strategy, building blocks, runtime, deployment, concepts, decisions by module,
quality from the milestones' triggers and tests, risks and debt, glossary) with the prose of the repo's reference YAML,
and one page per module of the store's registry (what it does, the decisions in force on its nodes from the answered
DDRs, earlier ones folded, its rules, specs, items and open questions); `brain sync` keeps it current once the folder exists.
`--public` renders a public repo's neutral reference by feature domain, from its features only (this repo's own is
[docs/reference/](../../docs/reference/README.md)). `brain reference --asof POINT` renders it as of a wave, a milestone,
an era, a date or a git ref, read from git, with what changed since the wave before and a pending milestone's
target view, under `BRAIN_HOME/views`, never into the repo. See [docs/views.md](docs/views.md).

### The documentation graph

`brain sync` also writes `notes/docs_graph.md` for a store with the `Doc` type ([docs/docs-graph.md](docs/docs-graph.md)):
every doc file with its kind (Diataxis, generated and dated specs apart), last commit, declared owner, the nodes it
cites and the docs that cite it; the links declared between docs (`depends_on` with `props.reason`); and the docs to
re-read (`doc.stale`): a hand-written doc whose cited node or declared parent changed after its last commit, by
section. `brain check` warns on them, the scout (`brain audit --diff`) names the docs a change should have re-read,
and `brain docgraph emit` writes the graph as a [docgraph/v1](docs/docgraph.md) document.

### The documentation graph's contract

`docgraph/v1` ([docs/docgraph.md](docs/docgraph.md)) is the neutral, public format of a documentation graph: its
decisions, documents and sections, milestones, criteria, items, changes, tests, threats and modules, typed edges named
as the Brain names them, a source on every node and derived edge, declared links with their reason, and the findings
of named checks every producer and reader mean the same way. Any program may emit it (a repository's own docs
command, the Brain's doc graph); `brain docgraph validate FILE...` checks a document against the schema
(`schemas/docgraph.schema.json`) and `brain docgraph checks` lists the named checks. Neither needs a brain.

A brain reads the documents of the projects it only reads (`access: read`) without writing to them:
`brain docgraph pin PROJECT --from CLONE --ref REF --file PATH` copies the project's document from a local clone at a
commit (`git show`, never a checkout), validated, to `docgraph/PROJECT.json`, committed by PR; `brain docgraph join`
reads the brain's own graph, those pinned copies and the documents the brain keeps for itself as one graph, ids
namespaced by project (`item:example/25`), and runs the named checks again across it, where an edge of one document
reaches a node of another. The technical reference gives each pinned project a page (`docs/reference/read/`).

### Generated READMEs

A repo opts in by holding `readme.yaml` at its root (`schemas/readme.schema.json`): the text only a person writes, what
the repo is, why, how to start, its own notes and the commands its README quotes. `brain docs render --write` then
writes its `README.md` from the engine's template (`templates/readme/README.md.tmpl`) and the facts of their sources:
the features recap (counts by status and domain, the top ones, a link to the repo's `FEATURES.md`, written too), each
quoted command's usage from its `--help`, and, for a private repo, the active specs, recent ADRs and pending milestones
that touch it; a public repo's render is neutral (the features' public titles, no record of the private brain).
`brain docs check` exits 1 when `readme.yaml` misses a field, a quoted command is gone, or `README.md` is not the
render (a hand edit, or a stale render: a feature, a command's help or the graph changed); `brain check` runs it
(a stale README is a stale view, [docs/views.md](docs/views.md)). `brain sync`, so the one writer `brain views
--write`, writes the root's README again with the other views once it is generated (its first render, over a
hand-written README, stays `brain docs render --write --force`; another repo's is written with `--repo`). A repo
without `readme.yaml` is never read.

### Standards

The standards registry holds engineering standards as data ([docs/standards.md](docs/standards.md)): one row per
standard, its domain, statement, the profiles it applies to, the stage it is required from, how it is enforced and by
what check, the languages that check covers and how the Brain itself meets it, in catalogs (the engine's own, and a
brain's local ones). A project opts in with `projects.yaml` `standards: {profiles, stage, include, exclude,
catalogs}`; `brain standards list|show|check` reads them, `brain check --all` checks each project's opt-in, and
`brain brief` lists the project's standards as its invariants. A project without the key follows none.
The other consumers read the same applicable rows, by enforcement level: `brain review prep` adds a **standards**
lens of the `review-lens` rows to its packet (`brain standards lenses`); `brain audit` measures `standards.gap` (P2,
never in the scout), a row whose check covers neither a repo's language nor a slot its `tools:` declares;
`brain standards rules [--write FILE]` prints the `rule` rows as a section of rules text (only what needs
judgement); `brain standards ci [--write FILE]` prints a GitHub Actions skeleton from the `check` and `measure`
rows with an adapter, one step per slot and repo in its folder, each failing until it is filled with the project's
own tool. `brain standards score [--json]` rates each applicable row from the project's `standards.coverage`
(`{id: status}` or `{id: {status, by}}`): 2 for have, 1 for partial, 0 for none or not said (listed, so the score is a
floor), a row of n/a left out; it prints the points by catalog and domain, the total and its band (prototype,
production from 18 of 34 points, hardened from 28 of 34).

### A project's own formats

A project registers its own persisted formats, in any language, under `projects.yaml` `formats:` (id, glob, repo,
class, version, schema, fixtures, a `check:` command that exits 0 or 1, its timeout), and the glob check of its
database migrations under `migrations:` (`when` files whose change adds a file of each `add` glob)
([docs/formats.md](docs/formats.md#a-projects-own-formats)). `brain check` judges the declarations always; the
commands run only on demand, `brain formats check` (or `brain check --formats`), each in its repo's checkout, with
no shell, bounded, a pass or a fail cached under `$BRAIN_HOME/formats` by the hashes of the files it judges; `brain
formats list` prints them. The scout (`brain audit --diff`) finds a `when` file changed with no new migration or
fixture: a NEW `format.migration` finding, or a `Justified:` line.

### Language adapters

A repo plugs its own tools in through `projects.yaml` `repos[].tools` (`brain.langs`): for each slot (lint,
typecheck, test, coverage, format), the report file its tool writes and that report's format (SARIF, JUnit XML,
Cobertura, lcov, coverage.py's JSON, istanbul's summary), so a TypeScript or Swift product is read through its own
tools. The engine reads the reports and runs nothing: the project's CI or its developer writes them. `brain audit`
measures `lang.report` for a repo that declares `tools:` (a report missing or unreadable, failed tests, findings,
coverage under 50 %), and `brain standards check` counts a standard whose `adapter` slot a repo declares as covered on that repo's
language. A repo without `tools:` is read as before. See [docs/standards.md](docs/standards.md), « Language adapters ».

### The impact of a change

`brain impact [--diff BASE|A..B]` says, before merge, what a change's code carries in the graph
([`docs/impact.md`](docs/impact.md)): the symbols it touches in the code index (`brain index`: GitNexus, or
codebase-memory-mcp first on a worktree, [`docs/code-index.md`](docs/code-index.md)) and their callers, the CodeRefs
that name them, the nodes relying on those, then a checklist: the features whose status may change, the docs to
update, the ADRs and specs to re-read, the tests to run (one `pytest` line) and the CI jobs that run them, the open
items that deliver those features and the decisions pending on them. Without a code index it works at the file level,
a Python symbol looked up by the AST, and says so on its second line. `--backend gitnexus|cbm` names the code index.
`brain code-map` resolves each active CodeRef to its GitNexus node and reports the coverage: symbols and files with a
CodeRef. xerj is an opt-in third backend, never a default: `brain index --backend xerj` indexes a `git archive`
snapshot of each declared repo, the adapter's search returns its ranked rows, and its node is a stack started and
stopped by `brain index --backend xerj --serve|--stop` (feedback off, lexical, no autostart;
[`docs/code-index.md`](docs/code-index.md) « xerj »).
`brain impact --markdown` prints the checklist as a PR body's section (tasks ticked by hand, every text escaped);
the cockpit's Health tab shows the impact of the branch it runs from (its Impact view); a project's `overlays:` (another
repo's store read with its own, read-only) are walked too.

A decision can be pinned to the code it governs ([`docs/pins.md`](docs/pins.md)): `brain adr pin ID --touches
PATH|CODEREF --holds LINE` writes `pins.yaml` beside the decision log (an ADR, an SDR or an answered DDR; the `holds`
line never edited, an override being a new ADR). `brain impact --diff` lists the pinned decisions a change touches,
and `brain review check HEAD --pr N` and `brain merge-ready` refuse until the PR body says, for each, `Keeps <ID or
alias>` (a decision in force) or `Overrides <ID or alias>: why` (one a later ADR supersedes, written first: `brain adr
new --reverses ID`, an answered DDR's id included). In a public repo's PR, which may not name a private decision, it
says the pin's alias: `brain adr pin ID --alias NAME` (refused when the public check would refuse it: the shape of a
graph id, an ADR's title), else `pin-<8 hex>`; the gate's lines give it.

### Tests linked and coverage

`brain sync` links each feature, item or hook to the test modules of its code (`tested_by`): the tests brain audit's
evidence names, the tests that import the module themselves, and for a CodeRef of a symbol the tests that name it, or
that ran it by the store's coverage summary. `brain coverage --repo R --run --write` runs a repo's suites under
pytest-cov with test contexts and keeps that summary in the store (`coverage/<repo>.json`); `brain audit` then
measures `test.coverage`, `feature.tests` reports a feature no test covers, and `FEATURES.md` shows each feature's
coverage. `brain test --changed` runs the test modules a change touches by that summary first (shadow mode: missing
or stale evidence widens the answer to the whole suite, which the CI runs before the merge); `--verdict` keeps
pytest's whole output in a log file, blocks until the run ends or its `--deadline`, and says three lines (PASSED,
FAILED or TIMEOUT with the counts and the log, the failed tests' ids, the next command). The suites running at once
on one machine take their `-n` workers from one pool (config.json `usage.guard.test_workers`, default the logical
processors; `brain.testpool`): a run waits when the pool is full, or starts with half of what it asked or more, and
says who holds each slot (session, pid, start); `brain test --slots` lists them, and a holder whose pid is gone is
reclaimed. `brain gate` and `brain ship` take theirs through `brain test`. The rules:
[docs/tests-graph.md](docs/tests-graph.md).

### The module map

A brain built module by module keeps the registry of its modules in the store (`notes/graph/modules.yaml`), and each open item names its module (`props.module`, `props.modules_secondary`). `brain sync` writes `notes/modules_graph.md`: per module its phase, its items done and open, and the gaps. `brain check` warns about an open item the map does not place, and about a feature or a done item with no module (the technical reference reads them by module). A programme's registry can live in another store (`config.json` `modules.store`) and be a read copy of the platform's documents, written by an agent session: `brain modules --check` validates the imported entries, the view generates the counts and lists the divergences between the documents, `brain modules --diff` says what an import changed; the map of realisations says who realises each module and where; `personas.yaml`, beside the registry, holds its presets (sets of modules and distributions), and `brain modules --personas` checks each one closed under the hard dependencies and, for a preset without AI, free of AI modules and of the distributions that ship them. Every node of the store gets its organ, the module it serves: its own `props.module`, else the modules of its neighbours placed by hand (a doc section, a test, a piece of code, an ADR placed by the items and features it is linked to), with the votes behind it; the view counts them by node type and lists the hand placements the links contradict, and `brain item show` and `brain features show` print a node's organ. See [docs/modules.md](docs/modules.md).

### Waves and eras

A wave is a release's batch of work: a milestone of kind wave (`props.kind: wave`, `props.week` optional), whose
members are work items (`part_of`), itself part of a milestone or an era. Its id carries no version
(wi-brain-wave-ids-decoupled): `wave-sN`, N its place (`props.seq`); its release is a label, a reached wave's
`props.shipped_as` (what its version PR shipped), else its `props.release` (a legacy `wave-X.Y.Z`, or a release pinned
by `brain wave import` or `--carry-to` when it is not the computed one), else computed, the next patch after the
release the last wave before it that was not dropped shipped as (`props.shipped_as` is also what the later waves count
from, and it still resolves the wave). When a wave ships as a higher version than planned, the later waves' releases
follow without an edit. A dropped wave holds no release (the next wave counts from before it; after only dropped
waves, the first live one takes their release); its id still resolves. An era is a milestone of milestones (`props.kind: era`), whose exit is a Go/NoGo question put to the owner
once its milestones are reached (`props.exit`; `props.stage_to` and `props.serves` optional). `brain check` refuses a
`props.release` that is not `X.Y.Z`, a wave with no release (nothing before it to count from), two waves of one release,
a pending pinned release a jump left behind (at or below what the wave before it shipped as), a `props.seq` of 0 or a
place two waves hold, an item in two waves, a wave holding a milestone, an era
holding an item, a `carried_to` that names no later wave, and a dropped wave that still holds an open item; it warns
about a reached wave that still holds one, a `carried_to` that names a computed release (it moves with the waves
before it: name the wave id), a wave in no milestone or era, an era without its exit and an era whose
exit is due. Those rules run
in a store that holds a wave or an era; any other `props.kind` on a milestone is refused there. The kinds are in
[docs/formats.md](docs/formats.md) (« Milestone kinds »).

`brain sync` writes `notes/plan_graph.md` (beside the store's other views; only for a store with a wave or an era,
and `brain sync` is its one writer): the tree era > milestone > wave > items, each item with its status and what waits
on the owner (its `props.open`, its `external_blocker`, the pending DDRs on it), each wave's carried items first,
then the startable ones. `brain next [--explain] [--json]` prints its first part at zero token: the current wave (the
lowest release not closed), its quick wins, its items carried from an earlier wave, its startable items, what waits on
the owner, the other open ones, then the next wave. Under the current wave's head, the release forecast: whether it
ships as the patch it is named for or as a minor, the first PR that tipped it and why (`release_check.py --preview
--ref --json` on the engine checkout's `origin/main`, `brain.nextrelease`; `brain wave check X.Y.Z` says it too;
`docs/release.md`, « The release preview »).

Each group, here and in the view, is ranked (`brain.ranking`): the owner's priority first (a confirmed one before the
same one proposed), then the owner's explicit order (`props.order`, a number, lower first), then WSJF, value over
effort. The value is derived from the graph by default: a base of 1, plus the value of the features the item delivers
(`delivers` edges; a feature's `props.value` high 3, medium 2, low 1), plus 1 when it moves a milestone of the roadmap
(`part_of` a milestone that is not a wave or an era), plus 0.5 per open item that depends on it. The owner overrides
it with `props.value` (high 5, medium 3, low 1 on that scale) and `props.value_reason`; `--explain` lists the items
whose value the owner set, so that frequent overrides show the weights are wrong. The effort is the hours of the
item's size (« Item sizes »), an unsized item counting as M. A quick win is a carried or startable item of size S
whose value is high (the owner's, or a derived value of 4 or more); the wave's quick wins are named on a line of their
own at its top, the rows keeping the rank's order. A wave keeps about a fifth of its places for them (its quick-win
slot, `brain.waves.QUICKWIN_SHARE`: one place at least): `brain next` and `brain wave plan` say the slot, the wave's
items of size S and high value that fill it and, while a place is free, the startable quick wins outside the wave (in
no wave or a later one; not twice across the current and the next wave) that would, each with the command that
moves it there and leaves it in one wave (a link; for an item of a later wave its edge removed first; for a carried
one its `carried_to`). A closed wave has no free place; the generated view leaves the slot out. `brain forecast` derives an item's value the same way. `--explain` puts
each score's parts under its item: `score 12.5 = value 3.75 (base 1 + features 2 + unblocks 0.75) / 0.3 h (S)`. The
cockpit's frontier takes the same order by default, sorts by score on demand, and its column chooser adds the size,
the value and the score. Every number is a written setting of `brain.ranking` (`SCORE`, `VALUE`, `HIGH`), which
`brain forecast` shares for its tie-breaks.

**Every project at once** ([docs/next-all.md](docs/next-all.md)): `brain next --all` (or `--scope REF`, a node of the
scope tree) prints one table of the registry's projects, each with its open wave and its open items startable, doing,
blocked, waiting on the owner or claimed, then the open items of all of them, in a wave or in none, in four groups
(`brain.backlog`): small with a large effect, medium with a large effect, large ones (one at a time), everything else.
A large effect is a P0 or a P1, or a P2 that frees 5 open items or more in every store, directly or through others; an
item without a size counts as M. `--top N` lists N of each group (5). A project whose items live in another store counts
those and says where; a read-only one is shown and never read; what waits on the owner is marked. `--explain` says each
part of an item's place, `--json` is `next-all/v1`.

**Prerequisites** are read where they live: in the store that holds them, and, for one merged in the engine, in the
release the brain pins (`engine.pin`): until a tag that holds the pull request is pinned, the item that uses it stays
« after » it, an item of the engine itself excepted (`brain.releasedeps`). `brain next` ends with the items, in a wave
or in none, whose last prerequisite was met in the last 3 days (`brain.ready`); the alerts pass carries them at level
info (source `ready`).

**Open items that look finished** (`brain.deaditems`): `brain next` names them, in a wave or in none, and closes none.
*Delivered, to close* (`--json`: `delivered`): the item waits for a release alone (`props.external_blocker`) and the
pinned one holds the engine pull requests it records and every one its blocker names; or it has no blocker, is not
`blocked` and every pull request of its `props.pr` is merged, in the engine or in a registered project's repo. The
item's own pull request is the one its `props.pr`, `props.merged` or `props.merged_<date>` records: one that the blocker
alone names is what it waits for, not its delivery. One doubt keeps an item out:

- a word in one of these records, a `merged` prop beside `props.pr` too, besides references, dates, commits and
  « merged » (« 1 of 3 », « then the docs »), a pull request there that did not arrive, or a `props.pr_2`; a `merged`
  prop may also say « on <the owner>'s word », by a name of config.json's `identity`, and nothing around it;
- a step in the blocker besides those from a merge to an install: one release awaited (« the engine release that carries
  `<repo> #<n>` »), its tag, its pin PR, the install on each machine; a version later than the pin (the pin itself after
  « next » or « after »), a day after the pinned tag's;
- `props.needs`, `waiting_for`, `gate`, `after_external`, `external_note`, `every`, `start` or `scheduled`, a key that
  starts with `left` or `open`, an open lot of `props.lots`, a standing debt item; `props.done` or `dropped` on an open
  item, which was reopened on purpose;
- a pending DDR, a prerequisite not met, an open item that is part of it, a claim another worker holds, a wait on the
  owner said in prose only, as `brain check` warns of it;
- a pull request taken out since (a line of a commit that says « revert », « back out » or « roll back » names it, its
  merge commit or a commit of its branch), or whose repo is not known here (a bare `#12`).

The line of a released item shows the start of its blocker: the install it asks for on each machine is not read, check
it, then `brain item close`. *To look at* (`look_at`), as often wrong as right: a brainstorm whose answers are recorded
(`props.decided*`), a parent whose `props.lots` lists items alone, all closed; `props.left` takes it off the list. An
item only its owner closes (a life item) is in neither, nor, in an agent's session, an item of the personal sphere.

**The closest open items at creation** (`brain.neighbours`): `brain item add`, and a lesson that becomes an item, print
the three open work items whose titles share the rarest words with the new one's, so that a double is seen where it is
born. Nothing is refused nor linked: most often the neighbour is a parent, a sibling or the next step. An agent's
session is shown no title of the personal sphere, here and after a merge; when that cannot be told, nothing is said.

**Ageing** (`brain.ageing`): in `brain next`, an open P2 or P3 item (its priority confirmed or proposed) climbs a
quarter of a priority band for each full week of age beyond 14 days, one band at most (`GRACE_DAYS`, `PER_WEEK`,
`CAP`). A P3 at the cap ranks among the P2s by its score; a P2 at the cap reaches the P1s' band and ranks after every
P1, so no aged item passes a fresh P1. A P0 or a P1 never ages, nor an item without a priority. An item's age runs
from its `props.created` (`brain item add` stamps it), else from the day of the first commit that added its node to
the store (one `git log` over the store's folder, cached in `<BRAIN_HOME>/cache/ageing/` for every worktree of the
repository and extended from the last head read); an item with neither is not aged. A store git cannot read, a
shallow clone (its oldest commit, a graft, would date every node that day) or a `git log` that fails or outlasts its
bound (`LOG_TIMEOUT`, 300 s) dates nothing from git and caches nothing new, said on a line of `--explain` and in
`--json`'s `ageing.skipped`. Days are local calendar days: today is the machine's date, a commit's day its author's. `--explain` adds the climb to the score's line:
`score 0.25 = value 1 (base 1) / 4 h (XL); aged 71 d (created 2026-10-01): P3 -> band 2`. The planner's lots
(`brain wave plan`) and the cockpit keep the unaged rank: the oldest items reach a wave through its own levers.

**Priorities proposed, then validated** (`wi-brain-priority-proposal`). `brain item add` without `--priority` (and
without a `priority_proposed` prop) proposes the new work item's priority at zero token, never applied: it writes
`props.priority_proposed`, its `priority_proposed_reason` and `priority_proposed_by: score`, the mark of a proposal
not validated. The score is `brain.ranking.propose`: the value above (what it delivers, a milestone moved, what it
unblocks), plus 1.5 when it is placed in the current wave (0.5 in the next one), 2 for a stated deadline within 14 days
(1 within 60; its own `due` or `deadline`, or a pending milestone's it is part of), 2 for the owner's words of urgency
in its idea (`urgent`, `bloquant`, `critical`...; -0.5 for `later`, `plus tard`, `à réfléchir`...; the text in « » or
“ ” when the idea quotes the owner), and its size (S 0.5, L -0.25, XL -0.5); a total of 4 or more proposes P1, 2 or more P2,
less P3 (`PROPOSAL`, `LEVELS`, `WORDS`). A P0 is never scored, only inherited: the best validated priority of an open
item that waits on it (`depends_on`, `gated_by`) wins when it is higher. `brain queue` and `brain next` end with the
lane of the priorities proposed and not validated (their count by level, the first ones; `--json`: `proposals`), and
`brain item priority` lists them in `brain next`'s order with their reasons. The owner validates by batches:
`brain item priority ID... --accept` (as proposed), `ID --set P` (another level), `--all --accept`; each writes
`props.priority` and `props.priority_validated` (« <owner>, <date>: P1 as proposed », or « P2 (proposed P1) »), the
proposal kept beside it, so that how often the owner changes it can be counted (`brain forecast`'s keep rate reads the
stamp). `brain sync` recomputes the score's proposals whose signals moved (`brain item priority --recompute [--write]`
does it on demand) and never touches a validated priority (`props.priority`), nor a proposal another module wrote (the
audit's, a lesson's). `brain item priority --backfill` reports what the score would propose for the open items whose
priority carries no validation stamp, against the priority they hold, and writes nothing; with `--write`, it writes
the score's proposal beside each priority it disagrees with (`priority_proposed`, its reason, `priority_proposed_by:
backfill`) and never changes `props.priority`. The lane lists those as `P2->P3?` (the priority held, then the
proposal): `--accept` takes the proposal, `--set P` keeps or picks a level, both stamping the validation (« ..., was
P2 » or « kept against the proposal »), after which the item leaves the backfill. `brain sync` does not recompute a
backfill's proposal: a new `--backfill --write` refreshes it, and takes it away where the score now agrees; an item
carrying another module's proposal is left.

**Milestones proposed, then validated** (`wi-brain-milestone-at-creation`). `brain item add` without `--milestone`
(and without a `milestone_proposed` prop) proposes a milestone for a new open item when its links point to one: the
pending milestone (never a wave or an era) that holds the most items of its spec, else the most of its `depends_on`
neighbours, else the most items of its theme. It writes `props.milestone_proposed` and `props.milestone_reason`, and
attaches nothing. The owner validates with `brain milestone apply --only ID --write`, or gives another with
`--only ID --set ID=MS --write`; without `--only`, every other proposal is applied too. Such a proposal is a guess:
`apply` clears it, attaching nothing, once the item is closed or placed, or the milestone no longer pending, and
`brain milestone suggest --only ID --write` moves it to what the links say now, or clears it when they say nothing
any more (without `--only`, it also proposes for the other open items in no milestone). `suggest` never changes a
proposal that was given by hand. The generated board shows the proposal as `ms-x?` beside the item, under « No
milestone », and the roadmap says for how many items each pending milestone is proposed; a guess that no longer stands
is in neither.

What holds a node without being work is written as data, `props.gate` ([`docs/gates.md`](docs/gates.md)): a calendar
count of days (from a date or an item's end, with a reset rule), a counter to reach (`ddr.answered`, `items.done`, or
one's own pace), another project's item (`<project>:<id>`), a machine with its ready range, a Go/NoGo. `brain
forecast` draws each one, and reads the owner's pending blocking DDRs and pending action DDRs as gates of the items
they name; `brain check` warns on a trigger that names a duration with no gate, on an `after_external` that does not
resolve and on a `due` date without its `due_source`; `brain queue` ends with what each gate holds.

The brain's loops are data too, `loops.yaml` at its root ([`docs/loops.md`](docs/loops.md)): each loop's scale
(micro, meso, macro, era, stage), trigger or period, owner, budget, stop condition, what it may do (propose, or a
gesture an ADR decided in advance) and last run, with the measured-loop fields for one that optimises. The loops stay
code; `brain loops` lists them, `brain check` refuses one without a stop condition or a budget, `brain sync` renders
`notes/loops_graph.md`, and a macro loop two periods past its last run raises an alert (source `loop`).

A shift is data too ([`docs/shift.md`](docs/shift.md)): a planned series of gestures a person plays from a sheet
carries its steps, durations, stops, forbidden hours and what it touches in the sheet's front matter, or in a file
beside a sheet already frozen. `brain shift check` refuses a sheet and data that do not say the same thing; it plays
nothing, and never says a shift may start.

What a session knows of its owner is data too ([`docs/owner.md`](docs/owner.md)): a short card in the personal brain,
`notes/owner/card.yaml`, each field with the reach that says which sessions receive it (an employer's project gets the
level and the way of working, never the goals), and a dossier of 14 sections, one file each, read on demand by the
sessions of their personal sphere only. `brain owner show` prints the card, and with `--reach personal` the dossier's
sections, `brain owner check` refuses what breaks their formats, and no command that reads
the dossier prints a confidential section's lines. The engine holds the formats and the section ids; the values stay in the owner's repos.

`brain forecast --critical [<milestone>]` prints the critical chains its futures found: for each group (the backlog,
each milestone, era and wave), the chain of items whose ends set its finish in the most futures, each item with its
criticality index (the share of futures in which it lies on that chain, Van Slyke 1963), whether the chain is
capacity-bound (its links are lanes other items held) or dependency-bound (depends_on, or a gate counted from the
item before it: a Go/NoGo's lag after its dependency, a calendar from an item's end; « after a gate » when its first
item waited on an absolute one, a DDR's answer or a calendar day), and the share of futures it was that
chain; with a milestone (its id, its short name, `backlog` or `-`), its items' index, start and end p10–p90 and the
items of other groups on its chain. Its `--json` (and `latest.json`) carries the same as additive keys of format 1
(model 3): per item `start`, `hours` and `critical`, per group `chain`, and `past`, the ledger's first session and
done day of each done or doing member of an open milestone. The forecast runs in four steps, each its own module:
the model's inputs (`brain.forecast_inputs`), the futures and their event queue (`brain.forecast_sim`), the result
(`brain.forecast_summary`) and the text (`brain.forecast_text`), with the settings they share in
`brain.forecast_settings`; `brain.forecast` keeps every name they had there, the saved files and the entry points.
`brain.forecast_joint` makes one model of several projects' and runs the same steps on it: the projects of a
scope-tree node simulated together (one capacity counted once, one order, an item that waits on another project's
open item dated after it, each project's range from the same futures). `brain forecast --scope <node>` runs it
(docs/gates.md, « What reads them »); `--all` still runs each project alone.

Before it, `brain wave close-merged X.Y.Z [--repo NAME]... [--repo-dir D]... [--since REF] [--until REF] [--write]
[--json]` closes the items the merged PRs finish (brain.closemerged, zero token, git only): the PRs merged on each
repo's default branch since the last release tag before X.Y.Z (up to its own tag once cut), each mapped to its
items by the changelog fragment it added (`changes/<item>.md`, `<item>-upgrade.md`) or an item id in its title;
each open one a fragment is named after closed done with `--pr "<repo> #N"` (after the refs its `props.pr` holds), the PR's title as the
outcome and its merge's date. The fragments are those of `changes/` and `packages/<name>/changes/`, named
`<item>.md` or `<item>-<section>.md`; a revert PR (`Revert "<title>"`) takes the PR it reverts out. Two kinds of
open items are left open and said: « work left, not closed », an item that still holds work whatever merged (a step left,
`props.left` or `left_<date>`; a question, `props.open` or `open_questions`; a gesture awaited,
`props.external_blocker`; a last `progress` record that says « left: ... », which a later one releases; a standing item); and « named by a merged pull
request, not closed », an item that a title alone names, since the PR that files an item or does a part of it names it
too (`--json`: `kept`, `named`). A fragment of a part whose rest no prop records still closes its item: read the plan
before `--write`. The repos read are the project's, then those of the projects its store hosts (« Hosted projects »). A
hosted project's repo, whose tags are its own versions if it has any, is read from the day the wave before was reached
(`props.reached`; the nearest earlier wave that says its day), that day included, to the day this one was; the plan's
range says so (« by day »), and a `--since` or `--until` it does not hold leaves it read so. When no earlier wave says
its day, it is not read, and said. It also lists the
items already closed, the PRs and fragments that name no item, and the wave's open items that no merged PR names;
`--write` is refused while a repo could not be read (no tag, no such day: `--since`, or leave it out with `--repo`).
The default branch is read as last fetched. A rebase merge leaves no trace of its PR and is not read.

The version PR closes its wave (`docs/release.md`, « 1. Before the version PR »): `brain wave close X.Y.Z --carry-to
X.Y.Z+1 [--drop ID]... [--write]` closes the wave of that release, or the current wave when the release jumped (X.Y.Z
the next minor or major after the release the current wave counts from); it carries each open item by name to the
later wave (`props.carried_to`; a pending wave, a new `wave-sN` created beside the closed one when that release has
none yet, which goes last) or drops it, then reaches the wave with `props.shipped_as` X.Y.Z; it refuses while an item
is neither. `--carry-to` is read against the plan once the wave is closed: after a jump to 1.1.0, `--carry-to 1.1.1` is
the wave that follows, not a second 1.1.1, and a created wave pins its release only when it is not the computed one.
A later pending wave labelled as the current wave's jump makes the release ambiguous: the close and the closure say so,
naming both. An item carried again keeps the
waves it went through (`props.carried_via`). `brain wave check X.Y.Z` is the rule alone, and `release_check.py --store
DIR` applies it to a version PR, which also wants the wave reached and no pending wave left below the version (its
« the wave X.Y.Z in DIR » line names the wave checked and the engine that read the store). A wave reached without
`props.shipped_as` (by hand, or by an engine up to 0.5.0) is read through the last tag (`release_check.py` knows it;
`brain wave check X.Y.Z --tag vP`): the wave labelled so shipped as itself, the one reached after it ships as X.Y.Z;
when the tag does not tell and it could have shipped as X.Y.Z, both refuse until `props.shipped_as` records it.
`brain wave add [X.Y.Z] --parent MS [--week W]`
adds a wave at once, `wave-sN` with its computed release (no DDR, unlike `brain milestone add`; X.Y.Z, when given,
must be that release, and a store's first wave names it); `brain wave rename WAVE [NEW] [--write]` renames a legacy
`wave-X.Y.Z` once (default `wave-sN`): the YAML values that name it (its id, the edges' `from` and `to`, `carried_to`,
`carried_via`) in the store's node and edge files, the generated ones too so that the store loads before `brain sync`
(a comment or a free text is left), a default title « Wave X.Y.Z » made « Wave sN », a pending wave's `props.release`
dropped (its release computed from then on), the old id kept in `props.renamed_from` (the provenance) and
`props.aliases` (the node aliases below), where it still resolves (the append-only logs keep naming it; a NEW that is
another wave's former id, or a name another node answers to, is refused); and `brain wave import [--from X.Y.Z] [--write]` turns the items' free-text `props.wave` into waves: one per
release a value names (`0.2.9 (decided ...)` is 0.2.9) from `--from` on, the earlier releases (already tagged) listed
and left out, the other values (letters, free text) listed for the owner to place.

`brain wave plan [X.Y.Z | --open] [--where K=V]... [--at-once N] [--workers N] [--hot NAME]... [--include-merged | --no-merged] [--json]` composes a wave's
lots at zero token (default: the current wave; `brain.lots`). `--open` cuts the lots of the open items that sit in no
wave instead (`brain.hosted.with_open`): no release label, no quick-win or starvation slot and no carry-with (there are
no places to fill), the merges read since the last tag before the current wave's release; `--json` says `open: true`
and its `id` is `wave-open`, a set no store holds. `--where K=V` (K `repo` or `module`, an exact match as a hosted
project's filter, V a name or names comma-separated, repeatable, every one holding) narrows the plan within the
project's slice; a hosted project (`backlog:` in the registry, « Hosted projects ») is planned from its host's store,
filtered, and `--json` carries the `scope` read (project, store, host, chain, where). First, the items merged but not closed count as done:
`brain wave close-merged`'s mapping (`brain.closemerged.overlay`, git only: the PRs merged in the project's repos and those of the projects its store
hosts since the last tag before the wave's release, or since the day the wave before was reached in a hosted project's
repo, each mapped to its items by the changelog fragment it adds or an item id in its
title) takes them out of the lots, the rounds and the quick-win slot's candidates and makes them satisfied
prerequisites, the wave's own listed in the plan's head (« Merged, to close (N) », with the `close-merged --write` that
closes them; a narrowed plan, a hosted slice or `--where`, says to close each by hand instead, since close-merged acts
on the whole wave) and the others as prerequisites satisfied; a repo that cannot be read (no tag before the release, not a
repo, git failing) maps nothing and is said, its items open, as are those of a PR merged by rebase (no trace on the
branch); so does a repo with no changelog fragment folder (a planning repo, whose PR titles name the items they file),
which `close-merged` itself still reads. A merged item that still holds work stays open, listed as « merged, work left,
kept open » with why, by `close-merged`'s own test: a standing item (`props.audit_repo` or `props.standing`), a step
left (`props.left`), a question (`props.open`) or a gesture awaited (`props.external_blocker`), another wave's apart (« kept open outside the wave », e.g. its standing debt item a fragment of a batch maps); `close-merged --write` leaves it open too. An item that a title alone names counts done here,
so that merged work is not started again, but `close-merged` does not close it: the plan names it (« a title alone
names », `--json`: `merged.titled`), to be closed by hand once checked. A merged item that takes the owner's clause (a life item: its
`props.typology`, else its project's `lifecycle.typologies`) stays open too, a prerequisite still to meet, listed as
« merged, left to its owner, open » with the owner's command (`--json`: `merged.owner`); `close-merged` leaves it open
as well, so the closing advice stays the same. `brain next`, `brain next --all` and `brain wave propose` read the same
mapping. `--include-merged` keeps them in the lots, said merged;
`--no-merged` reads no PR. Then each open item's predicted surface, weighted (`brain.collisions.weighted`): **strong** what says what it edits (a file, or a `brain.x`
module read as `brain/x.py`, that its title, `props.where`, `props.size_reason` or `props.files` name; the CodeRefs of
a feature it delivers with 6 CodeRefs or fewer; what a surface hook adds), **weak** what only stands near it (a file its
other props name, a spec document, a broader feature's or its module's CodeRefs; for an item with no strong entry, the
code files its module's last 5 merged PRs touched, read from the repos' last 100 first-parent commits and mapped to
items as `close-merged` maps them, a PR with no code file left out: `brain.lotpolicy.module_history`, « Surface from
module history »; a guess, so what it meets is a possible conflict, never a lot). The items that meet
on a **code** file, a strong entry on one side at least, share a lot (one session, one PR), run in the order of their
`depends_on`; a strong entry that is no code (a log, graph YAML, a generated file, a registry, a doc: the retro's
classes) counts with the hot files; two weak entries that meet are listed as possible conflicts and join nothing. The
hot files every PR adds to (the READMEs, CHANGELOGs, `formats.md`,
`FEATURES.md`, `config.schema.json`, the `changes/` fragments; `--hot` adds one), and those the repos' history shows so
(touched by 10 % of the last 100 first-parent commits or more, 5 at least, mostly by additions: one `git log --numstat`
a repo, `brain.lots.history_hot`; listed « Hot by history »), are counted apart and listed in the lots' order, to merge
origin/main before the push. A lot over the **convergence ceiling** (config.json `wave_plan.max_items`, 3 items, and
`wave_plan.max_points`, 4 size points: S 1, M 2, L 4, XL 8, an unsized item as M, so two L items never converge;
`brain.lotpolicy`; a value it cannot use, a key it does not know or a config.json that does not read is said on the
plan's head, the default kept), or whose longest `depends_on` chain is over 3, is split: the links through its most
shared file are cut first, and each cut file is listed as a merge-order note (« Lots split »): the lots it
parted still share that code file and may run in one round, an accepted and visible collision merged in the
lots' order (an ordering edge would turn a cluster of 20 items into 20 rounds; its cure is the monolith
candidate's split item). Each lot says its
points and the budget its brief starts under (400k up to 2 points, 600k up to 4, 800k up to 8, else 1M); `brain wave
propose` and the cockpit's plan views cut under the same ceiling. A code file 4 items or more say they edit is a
**monolith candidate**: the plan proposes its split item (`brain item add wi-<project>-split-<folder>-<name> ...`).
**Carry-with**: a startable item of size S created over 14 days ago, in no wave or a later one, whose strong code
entries all lie inside what the lot's items say they edit (their strong entries) is carried with the first lot it fits within the ceiling (« carried with », the
command that moves it into the wave). Beside the quick-win slot, a **starvation slot** keeps `wave_plan.starvation_share`
of the wave's places (0.1, one place at least; 0 none) for the oldest startable items: the wave's open items created
over 14 days ago fill it, and while a place is free the plan names the oldest startable items outside the wave (none
carried, none a quick-win candidate), with their age and the command that moves them. A broad
item (more than 30 strong entries, or a repo's standing debt item: `props.audit_repo` or `props.standing`) is a lot of
its own, in the last round when nothing waits on it. A lot that holds another's prerequisite comes a round earlier, the lots that unblock the most first. A round holds
at most: the smaller of the desktop app's working sessions (`usage.guard.app_working`, 5: the engine cannot read the
app's limits) and the sessions cap in force, less the master's; the lots the machine's test-worker pool holds at once
(`usage.guard.test_workers`, default the logical processors, over the workers a lot uses, `--workers N`, 4), or `N`
PRs verified at once (`--at-once`); the sessions one owner message starts (`usage.guard.app_starts_per_message`, 10).
The plan names the cap that binds and each lot that waits, with why (« Lots that wait »): the lots that hold its
prerequisites, a round's cap, or in the first round what lets fewer start now (the guards, the test workers free now).
It prints the rounds, the predicted conflicts, the possible ones, the lots split,
the hot files shared and the items with no known surface (each a lot of its own, unchecked), with what the memory guard and the last quota
forecast say now; it refuses nothing. While `usage.guard.wave_quota` is set, a round holds at most its `max_streams`
lots, and the plan says how many streams fit now: this session's live streams under `max_streams`, and the first
round's lots, each at the sum of its items' recorded estimates (`props.cost_estimate`; none: the median session's),
under `ask_over_pct` at the week's reset (docs/guards.md, « The wave quota gate »). `brain next` shows the current
wave's first round, and that line; it counts the merged items done too (its wave's counts, its startable and open
groups), said in one line, and the ones kept open, or left to their owner, in others. When the typology catalog
cannot be read (a broken install), no life item can be told: `brain next` goes on with every merged item counted open
and says so on stderr (`--json`: `errors`), as `brain next --all` does in its own `errors`, while `brain wave plan` and
`propose` stop with the reason, unless they read no merge. `brain next` says a bad entry in the project's `repos:`, or
a production checkout on another drive than its root (no relative path leads to it), the same way. Its lots leave the hot files by history aside (one `git log --numstat` a repo on every call: `brain wave plan`
reads them).

`brain wave retro WAVE [--repo NAME]... [--repo-dir D]... [--since DAY] [--until DAY] [--seen] [--all] [--json]`
measures a wave at its close, at zero token (`brain.waveretro`, [docs/wave-retro.md](docs/wave-retro.md)): over the
PRs merged in its window (from the day the wave before it was reached to its own), the rounds of merging the default
branch into each PR's branch and what each resolved (log, graph, generated, registry, doc, code), against the wave
before; the hot files and the monolith candidates; the CHANGELOG rounds and the ADR renumbers; the predicted surfaces
of the items delivered against the files their PRs touched; the stale startable items; the DDRs decided but not
applied. Each threshold crossed names the lessons that watch it (`props.retro_check`); `--seen` marks them seen again,
once per wave.

`brain wave placements [ID]... [--all] [--json]` says where each open item may go among the waves, at zero token
(`brain.placement`, [docs/placements.md](docs/placements.md)): its `props.place` when it has one (« `wave s11; after
wi-x; with wi-y; own-lot` », format v1, authoritative), else the placement words of its free text (`props.wave_planned`,
`planned_wave`, `wave_fit`, `wave`, `after_1_0`, the `decided_*` answers, `track`), resolved to wave places. Each item
is composed (in a pending wave now), pinned, a choice, constrained, free, out (owner, later, a trigger) or unparsed
(listed with its text, never guessed), each with its `props.place` form; then the questions it leaves: a choice, two
waves in one text, two sources that disagree, bounds that contradict, a wave reached or dropped, a wave or an item
named that is not there. It writes nothing; `brain check` warns on a malformed `props.place`. The wave composer reads
the same placements.

`brain wave propose [--waves N] [--from WAVE] [--items N] [--points N] [--at-once N] [--no-merged] [--against FILE]
[--all] [--json]` is the wave composer, at zero token (`brain.propose`, [docs/propose.md](docs/propose.md)): it drafts
the N waves (default 3) after the last pending one. Out first, each with its reason (blocked, external, owner, later,
a trigger, after an era's exit, pinned beyond the drafted waves, a `depends_on` cycle); then, wave by wave, the items
pinned to it and the prerequisites due by it (a pin's or a choice's, by the wave before), the overdue and the ones
a composed item waits on, those due before an era's
exit, then by rank (`brain.ranking`), each after its open prerequisites (or stacked in the same wave within a chain
of 3; an item its placement is `after`, in an earlier wave), within its placement's waves (a choice: one of its
waves), within a capacity in items and points (S 1, M 2, L 4, XL 8: given, else what the last reached waves closed),
a fifth of the places kept for quick wins; the items merged but not closed count done, but those that still hold work
and the life items, left to their owner. Each wave gets its release (a
minor when it holds a one-way door; a pending wave already composed keeps the plan's), its standing batches, its lots
and rounds (`brain wave plan`'s cutter, gathered into six sessions at most), its size against the capacity and what
waits on the owner; then the eras' due items, the items left out, the questions (a `with` pair split among them), the
checks and the risks; `--against` an earlier `--json` says what moved. It writes nothing:
the coordinator composes the waves from it.

### Item sizes

Every work item carries a size, the judgement of the session that writes it: `props.size` (`S`, `M`, `L`, `XL`) and
`props.size_reason` (one line). The scale, until the recalibration against the actuals moves it: S under about 0.3 h
of active time, M up to about 0.8 h, L up to about 2 h, XL beyond (to be split when possible); `brain.sizing.HOURS`
holds it as the hours the ranking reads. `brain item add ID --title T --size M --size-reason "..."` gives both (a size
without its reason is refused), `brain item set ID size=L size_reason=...` changes them (any case; a size off the
scale is refused). `brain item add` stamps a work item `props.created` (today) and, without `--size`, prints the
`brain item set` line that sizes it (`--prop size=m` follows the same rules as `--size`). `brain check` warns, never
fails, on an open item stamped `created` that carries no size, on an open item whose size is off the scale (a hand
edit; an edit that leaves the size alone is not refused), and on an open item with a size but no `size_reason`. The
proposals the engine writes itself (a lesson's prevention item, an audit's debt item) carry no stamp: the session that
adopts one sizes it. Items written before the rule carry no stamp: a
session sizes them once, in batches, reading each one (a script cannot guess a size: the free signals predict an
item's cost poorly).

### Reading a brain

Sessions read a brain through its commands, not its files: the graph's YAML, the decision log, the journal and the
generated views are long, and a hand read returns far more than the question needs. Each read command takes `--json`
and needs no `research_graph` on the PATH (the graph is loaded in brain's own process, with the other stores its edges
name; the list below is assembled from `docs/fragments/readme-reading/`, one file per command: « Adding a
command »):

<!-- fragments: docs/fragments/readme-reading -->
```
brain adr revisit [--all] [--today D] [--json] # the ADRs whose Revisit if is already met or lapsed: a node closed,
                                               # a wave closed, a day past, a config key changed (docs/revisit.md)
brain adr show REF [--titles] [--json]         # the ADR REF names (id, title, or the start of its id), else the ADRs
                                               # that decide the node REF (a rule, an item, a spec), with their text
brain adr target [--needs] [--json]            # the one-way-door ADRs against the register of future needs
                                               # (docs/adr-target.md: Scope, Target compatibility; advisory)
brain decision impact NODE|--diff [--as V] [--json]
                                               # what a change of a node, an ADR, a setting, a DDR's options or a
                                               # diff does to the decisions in force: invalidates, weakens,
                                               # enables, confirms, review (docs/premises.md « The impact »)
brain decision premise add NODE --rests-on ID | --revisit-when ID --when W | --affects ID --effect E | --assume S
                                               # a premise of any decision-bearing node, as graph data
                                               # (docs/premises.md); list [NODE] [--json]; rm NODE ID [--type T]
brain decision premise eval [NODE] [--write] [--json]  # the checks and premise triggers read at zero token; --write
                                               # (and brain sync) records status changes, files met triggers as
                                               # revisit DDRs in the decision queue (docs/premises.md)
brain decision premise list --propose [NODE] [--live] [--json]
                                               # the premises the prose names by id and the store lacks (Revisit
                                               # ifs, priority_reason, decided_*, milestone triggers), proposed,
                                               # nothing written: the backfill (docs/premises.md)
brain decision premises NODE [--json]          # what NODE rests on, what would reopen it, what it affects, and
                                               # what rests on it
brain graph export --format jsonld [--select TERM...] [--hops N] [--out FILE]
                                               # the store as one JSON-LD document (docs/graph-export.md): local
                                               # context, schema.org, SKOS, PROV-O; private stores at most
brain graph export --format lens | --to ADAPTER [--ttl-hours H]
                                               # the store as one lens document {lens, nodes, relationships, meta}
                                               # a graph gateway serves, its freshness declared (meta.freshness);
                                               # --to: through a declared export adapter, into its state folder
brain graph import ADAPTER [--from DIR] [--out DIR] [--dry-run] [--json]
                                               # an import adapter's Markdown records (front-matter ids and typed
                                               # links, md-records v 1) into a generated store of its own, the source
                                               # only read; what is left out in import.json (docs/graph-import.md)
brain graph split [--write] [--json]           # the work nodes to their own files, nodes/<id>.yaml, and their
                                               # edges to edges/<id>.yaml (docs/formats.md, « A node's own
                                               # files »): a plan, then --write; the writers follow
brain graphs [--project P | --all] [--json]    # every graph in one list: each store's layers grouped by speciality
                                               # (counts, written or generated, last commit), the catalogue's layers
                                               # it lacks, the code index, docgraph documents, the source files
                                               # (docs/graphs.md)
brain graphs --atlas [--project P | --all] [--json]
                                               # the graph atlas: what each graph is (typology, role, specialities,
                                               # backend, freshness and its reason, writer, readers), the shape of
                                               # each edge type, the relations (docs/graphs.md « The atlas »)
brain graphs search WORDS [--layer L] [--project P | --all] [--json]
                                               # every word in the nodes of every graph layer (ids, types, titles,
                                               # props), ranked by bm25 from one local FTS5 index rebuilt when a
                                               # store changes (docs/graphs.md « Searching the graphs »)
brain graphs pin PROJECT --from CLONE --ref REF [--graphs PATH] [--lenses PATH]
                                               # a read project's graph and lens registries pinned at a commit
                                               # (git show only) to $BRAIN_HOME/atlas/; the atlas reads them
                                               # (docs/graphs.md « A read project's registries »)
brain health jsonld | adapters                 # a graph adapter's declaration (tiers.yaml adapters, config.json
                                               # knowledge.adapters) against this machine: its requirements, its
                                               # fallback, its state folder (docs/tiers.md)
brain health [STACK]... [--all] --json         # the stacks' states as data (OK, DOWN, STALE, OFF), known or not, why
                                               # and when read; starts nothing, shows no stack of the personal
                                               # sphere (docs/formats.md, « Out: the stacks' health »)
brain item show ID [--history] [--json]        # its organ (its module, by hand or derived from its links), props in
                                               # full, edges both ways, the ids its props name, its blockers,
                                               # the ADRs behind it (direct, inherited, superseded) and its specs, the
                                               # DDRs that name it; --history: its changes from git (slow on a large store)
brain items [--status S]... [--all] [--priority P]... [--wave X.Y.Z|ID] [--milestone M]... [--prop K[=TEXT]]...
            [--text WORDS] [--type T]... [--repo R] [--limit N] [--json]
brain journal last [N] [--titles] [--json]     # the last N dated entries (default 1; 0: all)
brain leftovers file lot-bench.md [--write] [--take ID[=ANOTHER-ID]] [--skip ID]   # what a report leaves to no
                                               # node, as proposed items: the plan with each point's closest items,
                                               # then one item per new point (docs/leftovers.md)
brain today [--project P | --scope REF | --all] [--json]   # the owner's tasks: overdue, due, scheduled, then the
                                               # next actions by area, per sphere and project
brain agenda --week [--project P | --scope REF | --all] [--json]   # the same over seven days
brain agenda --review [--project P | --scope REF | --all] [--json]   # the weekly review: the notes inbox, overdue,
                                               # goals with no next action, waits over seven days, the icebox monthly
brain agenda --ics FILE [--project P | --scope REF | --all]   # the tasks as an iCalendar file for a calendar
                                               # application to read (- prints it), nothing confidential in it
brain loops [--check | --write] [--json]       # the brain's loops as data (loops.yaml): by scale, what starts each,
                                               # what it may do, its last run, the macro loops two periods late;
                                               # --check the rules, --write notes/loops_graph.md (docs/loops.md)
brain machines [--json]                        # the machines the read projects declare, from copies pinned at a
                                               # commit: names, hardware, system, plans, by a closed list of fields
                                               # (never an address nor a serial number; docs/machines.md)
brain machines pin PROVIDER --from CLONE --ref REF
                                               # read a provider's file (config.json inventory.providers) from a local
                                               # clone with git show only, keep the closed list of its machines
brain next --all | --scope REF [--top N] [--explain] [--json]   # every project's wave and items by state, then the
                                               # whole backlog by size and effect, the small ones first
                                               # (docs/next-all.md)
brain owner show [--reach everywhere|own|personal] [--section ID] | check | sections [--json]
                                               # the owner's card as a session at that reach receives it, then (at
                                               # personal only) their dossier's sections by state, a confidential one's
                                               # lines never printed; check: both formats; sections: the frozen ids,
                                               # floors and reaches (docs/owner.md)
brain owner set priority.now "open the second tea house"   # the owner's gesture: a field of the card, in place
brain owner pushback snooze 3d                 # the owner's gesture, on this machine: on, off, snooze a while
brain owner propose priority.now "hire a baker" --why "the lease is signed"   # what a session may do: ask, a
                                               # decision in the owner's queue
brain review-owed [--json]                     # the PRs merged without their review round, still to review
brain shift check FILE... [--json]             # a shift's data against its sheet: each step has its heading, each
                                               # block its step, each SHA-256 is the file's (docs/shift.md)
brain spec show REF [--section N | --toc] [--json]   # a Spec node, a Doc id (doc:<repo>:<path>::<key>) or a path
```
<!-- /fragments -->

An item closes with its evidence: `brain item close ID --pr "repo #N"` for a code item, `--evidence TEXT`
(repeatable: a render id, a document's version, a DDR) for another kind. The definition of done comes in two layers
(`wi-brain-done-by-typology`): a generic sentence for every item (documented, verified, linked, integrated, recorded),
then the clauses of its typologies ([docs/typologies.md](docs/typologies.md)): its `props.typology`, else its
project's `lifecycle.typologies` in `projects.yaml`. `brain item clauses ID [--json]` prints them; `--pr` is required
for an item that takes a PR clause (the software pack's), and for a project that declares no typology, as before;
`--evidence owner` for an item of a person's own life (the `life` pack's clause: the owner marks it done, in their
own terminal; an agent's session that gives it is refused, and a PR does not prove it).
The evidence is shown where the PR is (`wi-brain-evidence-views`): the cockpit's item detail (an Evidence section
beside the PR), the digest's closed items, the items a lesson led to, `research_graph closed` (`evidence ...` beside
`pr ...`, and in its `--json` when there is one), and the journal's line that `brain item close` prints for `brain
journal add`: `- ID STATUS (PR; evidence TEXT): outcome`. `brain item show` prints it with the other props.

A task of the owner's own (an item of kind `life`, or one that recurs) carries the task fields: `due`, `scheduled`,
`start`, `every`, `area`, `context` and `waiting_for` (`wi-brain-task-fields`; their grammar, their check by `brain
check` and their mapping to Obsidian Tasks and VTODO are in [docs/formats.md](docs/formats.md), « Task fields »).
`brain task` is the owner's short form, refused in an agent's session (an agent proposes a task by a pull request):

```bash
brain task add "Renew the passport" --due 2027-01-15 --area admin --context @home   # wi-renew-the-passport
brain task add "Water the plants" --scheduled 2026-12-06 --every weekly:sun   # wi-water-the-plants
brain task done wi-water-the-plants   # evidence owner; its next occurrence: wi-water-the-plants-2026-12-13
brain task defer wi-renew-the-passport --to 2026-12-20   # its scheduled day; --start, --due move the others
```

**The agenda** (`wi-brain-life-agenda`, `brain.agenda`). `brain today` lists the open tasks at zero token, writing
nothing, each once: overdue, due today, scheduled today (or before, and still open), then the next actions grouped by
area; `brain agenda --week` does the same over seven days. The tasks that wait on someone (`waiting_for`), are blocked,
are not started and behind an item not done (in any project's store), or come later are counted, not listed. A date
outside the grammar of the task fields is named, never dropped in silence. An area is the id written on the task: no project
lists its areas yet. A code item's `due` is a deadline of the work, not a task, and `brain queue` stays what waits on a
decision:

```bash
brain today                          # the folder's project
brain today --scope personal         # the projects under a node of the scope tree, each with its sphere
brain agenda --week --all --json     # every project over seven days, as data (v 1)
```

A project with no graph to read here (its work lives in another project's store, or its store's folder is missing) has
unknown tasks, never none: its line says so. When a store is missing beside others, their tasks are listed and
« no graph to read at <store>: its tasks are unknown » follows them. Among several projects, one with nothing to say is
not shown, and the last lines name those not on this machine and those with no graph; one of these with a store left
out (below) is shown in its place instead, with both reasons. The Agenda tab's title says « no
graph here, tasks unknown: <projects> », and the project selector « 3+ due » where a count is not the whole one. In
`--json` each project holds `missing` (its stores with no graph here), `error` (why nothing of it was read, '' when it
was), `unread` (the items with a date outside the grammar), `left_out` (how many of its stores the caller does not see)
and `tasks_left_out` (how many open tasks of its stores are those of a project the caller does not see, by that
project's `backlog:`).

The owner's own terminal and cockpit show every sphere. In an agent's session `brain today`, `brain agenda` and the
Agenda tab show no task of the personal sphere (the sphere `personal`, or a class floor of confidential or stricter)
but those of the project it works in: they say how many projects were left out, never which, and `--project` or
`--scope` on that sphere alone is refused (exit 2). A store that several projects list counts one point for the project
whose first store it is and one for the project whose root holds it most closely: it belongs to the one with the most
points, to each on a tie, and a session is not shown it when one of these is of that sphere. So a session is shown a
store that a project of that sphere lists second, in another project's root, and one inside that sphere's roots that
only another project lists; the calendar file (below) holds neither when that sphere's project is confidential. The cockpit's other panels keep every project of its scope. The
SessionStart hooks name nothing of that sphere: the workspace banner is the session's own project's, and the health report counts the down watched stacks that
personal projects declare (`brain health` lists them) and says a silent alerts pass of theirs without its name.

**The weekly review** (`wi-brain-life-review`, `brain.lifereview`). `brain agenda --review` prints what is stuck or late,
at zero token, writing nothing: the notes that wait in the notes home's `inbox/`; the tasks overdue; the goals with no
next action (an open milestone of the owner's none of whose open items can move: each waits on someone, is blocked or
is behind an item not done); the tasks that have waited on the same person or event for more than seven days; and, in
the first seven days of a month, the tasks put aside (status `deferred`), to thaw, keep or drop. It ends with the count
of the week ahead, and its first line says how many projects could not be read. How long a task has waited is read from
the store's git history, on the branch checked out: a store with no history to read there (no repository, a store git
ignores or that has moved since, a shallow clone), or a wait not committed yet (`brain task` commits nothing), gives
« waiting since an unknown day ». An item another project's store holds is not seen as a
goal's action. In an agent's session the inbox is read from a project of the personal sphere only, and an item left out
because it is another project's by its `backlog:` still counts for its goal, so that no goal is said stuck for it. An
inbox folder that cannot be read has unknown notes, never none. On the owner's yes,
an agent may propose next actions, five at most in one pull request; it never ticks, moves or drops a task:

```bash
brain agenda --review --scope personal   # the review of a sphere
brain agenda --review --all --json       # as data: each project's goals, waiting (old: true, false, null) and icebox
```

Beside what `brain agenda --week --json` holds, that document has `review` (its version, 1), `inbox` (`notes`, and
`state`: `read`, `none` for a brain with no notes home, `away` for one not on this machine, `unread` for a folder that
cannot be read, `unseen` in a session that is not shown it) and `turn` (whether the icebox is listed).

**The tasks in a calendar** (`wi-brain-tasks-interop`, `brain.vtodo`). `brain agenda --ics FILE` writes the tasks of the
scope as an iCalendar file, for a calendar or a task application to read ([docs/formats.md](docs/formats.md), « Task
fields », holds the mapping). It is one way: a task is ticked in the brain, and the next export says so. The file holds
the titles in clear: a new one is readable by its owner alone (on Windows, by whoever may read its folder), and what is
confidential or stricter is left out and said (a project under such a class floor; every store it lists or that is
inside its root or a checkout its `repos:` or `production:` name, wherever else it is listed; the items it keeps in
another project's store, by its `backlog:`; a store `config.json` classes so). A task whose status a calendar has no
word for is named too.

All of it, for the file and for a session, is told by the places the registry names. Two projects keep a store of
their own inside a confidential root: one registered deeper, and one registered at the same root, for the stores it
lists. A checkout that `repos:` or `production:` names and that an entry is registered at is that entry's, whoever else
names it. With no entry registered at it, a checkout that a confidential project and another both name stays in the
brain, and so does a folder of another project that a confidential one names: the file leaves it out. A session is shown
it all the same when the project it works in names it too, or holds it in its root. The session's own project is told
otherwise: a session that works in a checkout a project names in `repos:` or `production:` may be that project's, a
confidential one included, and is then shown its tasks ([docs/typologies.md](docs/typologies.md), « At session start »).

A folder of a linked worktree goes by its place in the main checkout too, and a folder the registry does not name shows
none of a hosted project's items, for it may be a copy of the host. What the registry cannot place is read as what it is
there: a clone of a confidential project that no entry names, or one registered under another name; a worktree
whose main checkout git does not give (a submodule's, a bare repository's, one made with `--separate-git-dir`, one
whose main checkout has moved); a folder renamed on a worktree's branch; a store reached through a symbolic link in a
confidential root.

FILE is replaced only when it is an export of this command (exit 2 otherwise).
Exit 1: nothing was written, for one of these reasons, and the command says when an export before stays as it was (a
`--project` that is unknown, or named while the registry cannot be read, ends it before it looks at FILE):

- there is no task, or the scope, the registry or FILE's folder cannot be used;
- the file would be partial: a store does not parse, or a project or a store of the scope is not on this machine and the
  export before holds tasks that no store of this machine holds (delete FILE to write it without them);
- `BRAIN_STRICT=1 brain check --all` finds an error in `config.json`'s keys, its classes, the registry or the scope tree,
  and what is confidential cannot be told (any error refuses, one that touches no class too: the choice is not to guess
  which matters).

Keep FILE out of a git checkout, where `git add` would take the titles:

```bash
brain agenda --ics ~/Documents/tasks.ics --scope personal
```

Once its PR is merged, `brain close ID --pr "repo #N" [--write]` walks the rest of the definition of done at zero
token (brain.closing): from the PR as `gh pr view` gives it, the item closed done with the PR (after the refs its
`props.pr` holds) and its merge's date, the PR's title as the outcome unless `--outcome`; the journal's line at the
end of today's entry (a new one titled `--journal-title`, default `<ID> closed`, when today has none); the features
the PR's title or body names with a status (`feat-x: have`, or a feature's `public_id`) set as `brain sync`
sets them, a feature whose `status_merged` is that merge or later left as it is; the changelog fragment
checked (a fragment of the PR named after the item, `<ID>.md` or `<ID>-<section>.md`: none is said, never refused);
each milestone the item is `part_of` that it leaves with no open member, listed with its trigger (reaching it stays a
judgement: `brain item set MS status=reached`); the item's claim released when claims are on (« The release on
merge » below); then `brain tidy`'s plan of the PR's repo narrowed to its head branch
and the worktrees on it, where the PR's merge stands for tidy's 24-hour idle rule: a worktree made with `git worktree
add` that no session of the desktop app knows goes at once, and the head branch counts as merged when its tip is on
the head commit the PR merged (`headRefOid`: a squash or rebase merge leaves no ancestry). Never an unmerged branch or
a tip with commits the PR did not merge, a dirty or locked worktree, one an open session holds, one holding files git
ignores and `git worktree remove` would delete with them (a `.env`, local data, outputs; what a command rebuilds
aside: the paths are named), or the one the shell stands in: the plan names the `cd` out of it, then the
same command removes it; `--no-tidy` leaves them. Once a worktree goes, the temp folders of its Claude Code sessions
(`<temp root>/<slug>/<session id>`) go too, with no idle rule, unless a process holds them (« The temp folders »
below). Its lot's copy under `~/.cache/brain-tmp` (the head branch's last part, without the app's `-<hex>` and a
leading `brain-`) goes only once no worktree on the PR's head stays (one kept for an open session keeps it) and by
brain tidy's idle rule (nothing written in it for 48 h): the lot may still be working in another repo. `brain item close --pr` prints that `brain close` line. The plan
first, `--write` applies it, refused (exit 2) while the PR is not merged or the item is unknown; an item already closed
is left as it is and gets no journal line, its features still set. `--pr N` alone reads the repo of the current folder
(`--repo NAME` another; `--repo-dir D` a checkout outside the registry). When the close would be recorded in the main
checkout of the repo that holds the graph store, or in a checkout behind origin's default branch, the plan opens with a
WARNING and the way out: a fresh worktree, or the merge that comes first. The WARNING refuses
nothing, and a run that records nothing has none.

`brain items --wave` takes a wave's release or id: the items whose wave it is now (carried in included), and those in
no wave whose free-text `props.wave` names that release. `brain spec show --section` takes a heading's number (`2.1`),
its key (the last part of a Doc id) or the start of its title, and prints it down to the next heading of its level.
When a session reads one of those files by hand anyway, a PreToolUse hint names the command that answers (below,
« The Claude Code hooks »).

`brain items --json` prints research_graph's item rows, and each row carries `props`, the item's props in full (`{}`
without any; wi-brain-items-json-props): a program that ties items to its own parts reads a key of them there (a
map's `props.map`, for example) instead of one `brain item show` per item. The keys of a row are additive only: one is
added, none is renamed or removed (`tests/test_reads.py`). Props are the brain's own graph data, so the export goes
only to the local caller, as `brain item show` prints them; `brain serve`'s `/v1/items` carries them too, on loopback,
without the personal sphere's foreign nodes.

## Start your own brain

```bash
brain init ~/my-brain --owner "Your name"            # the plan
brain init ~/my-brain --owner "Your name" --apply    # writes it; a second apply changes nothing
brain init ~/my-brain --owner "Your name" --examples --apply   # the same, with the default spheres in scopes.yaml
brain init ~/my-app --owner "Your name" --public --apply # a brain kept in a public repo: its files say "the owner"
cd ~/my-brain && git init && git add -A && git commit -m "my brain"
brain check                                          # graph-check OK, and the boundary's public scan green
brain profile                                        # this machine's profile: Lite unless you choose another
brain item add wi-first --title "My first item"
# Claude Code, once: the brain's own folder is a local marketplace
claude plugin marketplace add ~/my-brain
claude plugin install brain-core@brain
```

**Choose your modules at the start** (the three screens, offline and with no telemetry; `brain.firstrun`):
`brain init ~/my-brain --owner "Your name" --interactive` asks who you are (a preset of the catalogue: Lite, Default,
Recommended, or a persona of a private catalogue, `--catalogue FILE`), shows your machine (what runs here and what is
recommended, from the probe), then lets you adjust (each module's box, its cost, its dependencies, what it pulls;
what the machine does not hold is refused). It ends on the same choice as one command (`--preset ID --with MODULE
--without MODULE`), which plans it without the screens. The choice is brain commands (`brain profile set BASE`, then
`brain mod disable|enable ID`, each `--apply`): the plan shows them, `--apply` runs them in order and logs each one
in `<BRAIN_HOME>/ledger/setup-<month>.jsonl`. What must be downloaded (a pip extra) is named, never fetched. The
catalogue is `brain catalogue emit`'s ([docs/catalogue.md](docs/catalogue.md)).

**The default spheres** (`--examples`, SCOPE-1 of the scope tree): for a person, `brain init` also writes
`scopes.yaml` with three spheres, `pro` (Professional), `personal` (Personal) and `academic` (Academic), the scope
tree's first level, and its view `notes/scopes_graph.md`; `brain project add NAME --parent pro` places a project under
one. A team gets none (a team has no personal sphere); in a folder whose `config.json` is already there, its
`identity.kind` decides (a re-run keeps that file, whatever `--kind` says). A sphere whose id a project of the registry
holds (the brain's own `--name pro`, an entry of a `projects.yaml` already there) is left out, and the plan names it:
a scope id is unique. The ids stay; a title is renamed by an edit of `scopes.yaml`. A `scopes.yaml` already there is
kept. The view is read from the new brain's own files, never from what `$BRAIN_PROJECTS` or `$BRAIN_SCOPES` name.

`brain init` writes, from a template (`--template`, default `generic`: `src/brain/templates/generic/`) and
`research_graph init`, never over an existing file. `--owner` may be left out in a folder that already has a
`config.json` (its `identity.owner`). The generic template:

| File | What it holds |
|---|---|
| `config.json` | the contract, v1: `identity` (the owner's id, the name the views show, `display_name`, a person or a team, a tenant), `registry`, `rules`, `memory`, `records`, `template` (its name and version), `engine` (this repo and the tag installed), `tier` (Lite by default), `adapters.claude` (the marketplace `brain` and its core plugin `brain-core`), `public` (no public repo yet; `deny`: the owner's name, this machine's user and host names); `brain config --keys` lists every key |
| `projects.yaml` | the registry: one project, the brain itself (`brain projects --keys`), its repo audited with the rendered plugin waived |
| `boundary.yaml`, `fixtures/README.md` | every file's side (`brain boundary`) at `readiness_max: 0`: `src/`, `tests/` and `fixtures/` may be published one day, so from the first commit `brain check` refuses a denied term, a secret, an e-mail address or a home folder in them, and a file no rule classifies; the commit guard (`public:boundary`) and `brain boundary --staged` refuse an unclassified file or a new denied term on the engine side before the commit |
| `source/packs.yaml` | the neutral source the agent files are rendered from: the marketplace's owner and one core pack with the engine's hooks |
| `notes/graph/` | the brain's graph store, its `owner` the same as config.json's, in three layers: the work (items, milestones, specs), the decisions (ADRs) and the records (DDR, Session, Action), which `brain sync` generates from `records/` |
| `.claude-plugin/marketplace.json`, `plugins/brain-core/` | the Claude Code marketplace and its core plugin (its manifest and the engine's hooks: the rules injection, the guards, the capture), rendered after the store by `brain render --target claude --write`'s code, so `brain check` passes at once |
| `notes/decisions.md`, `notes/journal.md` | the decision log and the journal, append-only |
| `rules/global.md` | neutral starter rules for every project (definition of done, decisions, scripts before rules): edit them |
| `CLAUDE.md`, `README.md`, `.gitignore`, `.gitattributes`, `memory/`, `records/` | the repo's own rules and what it is, LF endings (the hooks' shell scripts), the memory notes and the records |

A template is data and a manifest, never code: `template.yaml` gives its `name`, `version`, the `engine` versions that
can render it (`">=0.2.2"`), a `title`, its `graphs` (a list of `{name, store, schema}`, the brain's main store
first, each started by `research_graph init`, every later one with its board and roadmap beside its store and no
decision log, also when the first exists already; `schema: default`, the brain's base, or `layers: [records,
research, ...]`, its schema composed from research_graph's catalogue of layers with what they require and the
template's own layers, `layers/<name>.yaml` in its folder: `research_graph layers`) and its `files` (`{the brain's
path: the template's file}`, `""` for an empty one), rendered with `{owner}`, `{owner_q}` (quoted for YAML or JSON),
`{name}`, `{title_q}` and `{stage}` (`--stage`). It must write what config.json names (`projects.yaml`,
`rules/global.md`, `source/packs.yaml`, `memory/`, `records/`); the engine writes config.json, the graph stores and the Claude
marketplace itself. `--template DIR` takes a folder of your own holding one. A template is public data; the owner's
records live in their own brain. A template may `extends` one of the engine's (its files, appends, graphs and classes,
to which it adds or replaces its own: a file of the same path, its `graphs` when it gives some) and `append` a
fragment of its own to a file the base writes (`{the brain's path: the fragment}`; a YAML file must still read as
YAML). It may also `takes` parts of another engine template instead of extending all of it (`{the template: [the
brain's paths]}`: each path's file, or the fragment it appends there, from that template's own manifest, never its
chain, graphs or classes), so what that template adds later reaches it only when it names it.

### A project's brain, by profile

When the brain is a product's own repo, a profile's template starts it with what the profile needs
(`wi-brain-project-templates`; the standards registry, [docs/standards.md](docs/standards.md)):

```bash
brain init ~/my-tool --owner "Your name" --template cli --stage mvp --apply
```

| Template | The profile | The graph's layers (`research_graph layers`) |
|---|---|---|
| `cli` | a command-line tool | work, decisions, records, lessons, code, docs_tests, features |
| `local-client` | a local client (a desktop or mobile application with its own data) | the same |
| `service` | a service (a server, an API, a worker) | the same, operations and fleet |
| `data-pipeline` | a data pipeline | the same, data and operations |
| `research` | a research project | work, decisions, records, lessons, ideas, research, data, code, docs_tests |

Each one is the generic brain (its files unchanged), plus:

- the standards selection in `projects.yaml`: `standards: {profiles: [<profile>], stage: <--stage, default
  prototype>}`, so `brain standards list --applicable`, `brain standards check` and `brain brief` read what applies;
- the CI jobs, `.github/workflows/ci.yml`: the tests with their coverage (JUnit and Cobertura reports, a floor of
  50 % the owner raises as the stage moves) and compat-prev, the last tag's tests on the PR's code;
- the test harness, `tests/conftest.py`: a virtual clock (`clock`), fault injection (`faults.fail(module, "name",
  after=N)`) and the old formats' fixtures (`old_formats("fmt")`, `fixtures/formats/<format>/v<N>/older.*`), with its
  own tests, so the CI is green from the first commit;
- the format registry's skeleton, `docs/formats.md` (tolerant readers, strict writers; a format that moves is a minor
  version);
- the issue template, a task form in the brain's GitHub issue templates (reference, context, acceptance,
  dependencies, an estimate marked (e) with its author and date, the exit criterion served, a proposed owner), and
  the ADR template among its docs' templates (scope, target compatibility, a precise « Revisit if »): `_software`'s
  `issue-task.md` and `_project`'s `adr.md`;
- the actions of that CI named by their commit, a token that only reads, and `.github/dependabot.yml`, which raises the
  actions once a month;
- the boundary's rule for `.github/**` (the engine side: nothing private in it).

The bases `_project` (the ADR template: nothing of a code host, so a project that is not code, or not on GitHub, extends
it alone) and `_software` (the CI, the issue template and the `.github/**` rule, the harness, the format registry,
the code layers) are what the profiles build on: `cli`, `local-client`, `service` and `data-pipeline` extend
`_software`; `research` extends `_project` and `takes` the parts of `_software` it uses (all its files today, not its
graph, whose layers are its own). `--template` does not take a base. The CI and the harness are Python's first:
another language replaces their steps and keeps the jobs.

The profiles' names and the stages `--stage` selects are typology and stage ids, as are the graph layers'
`lifecycle` ids (`research_graph layers`): they follow the typology catalog ([docs/typologies.md](docs/typologies.md),
`brain typologies`), whose entries (`software`, `research`, `hardware-cad`, `creation`, `strategy`, `marketing`,
`organisation`, `compliance`, `life`) each map to the Vision's modules; the profiles are sub-profiles of `software` (and
`research` an entry), a sub-profile takes what its entry takes, and the standards' stages map to the layers'
(`prototype` → `explore`, `mvp` → `build`, `v1` → `launch`, `scale` → `grow`). An id this engine does not know in a brain's `standards:` selection, written by a
template of a later catalog, is tolerated: a note in read mode, an error only in strict mode (CI) (`--stage` itself
takes this engine's stages).

`brain project new DIR --kind K [--kind K]... [--stage S] [--template T] [--apply]` is the new-project wizard's
first slice (`wi-brain-project-wizard`): what the project produces (ids of the typology catalog: code products and
research first, STD-5; `strategy`, `creation`... are named and not offered yet), its stage, then a plan (the kinds
with their entries and the Vision's modules, the layers they are proposed at that stage and those the template's graph
lacks, then `brain init`'s plan) and `--apply`: the project's brain written by `brain init` from the first kind's
profile template (`trading` takes `research`'s; `--template` names another), its registry entry recording
`lifecycle: {typologies, stage}` (the lifecycle's stage: `mvp` reads as `build`), which `brain item clauses` reads.
Run again in a folder that holds that brain, the plan shows what the answers change in its entry (typologies, stage,
the standards' stage, the template) and writes nothing: an existing registry changes by a branch and a PR. The cockpit's Setup page
offers it as « A new project » (without `--owner`, the owner of this machine's personal brain).

Its second slice (`wi-brain-project-wizard-tools`) asks the languages and tools and the data:
`[--lang py|ts [--tool SLOT=TOOL]...] [--floor CLASS | --residency] [--personal-data]`. `--lang` is the language of the
brain's own repo (`repos[].lang`); each check's slot (`lint`, `typecheck`, `test`, `coverage`, `format`) takes the
language's usual tool (py: ruff, pytest, pytest-cov, `ruff format`; ts: eslint, vitest, c8, prettier) unless `--tool
SLOT=TOOL` names another the wizard knows (`brain.langs.TOOLS`: mypy, jest, tsc...) or `none`. A tool that writes a
report is written to the repo's `tools:` (its report under `reports/` and its format, which `brain audit` and `brain
standards check` read); one with an exit code only (`ruff format --check`, `prettier --check .`, `tsc --noEmit`) is
named in the plan and not declared. The Python defaults for the tests and the coverage write the reports the code
templates' CI writes (`reports/junit.xml`, `reports/coverage.xml`); the plan names the declared reports that CI does
not write (ruff's, mypy's: `brain audit` reads them as missing until a CI step runs their command), a template that
writes no CI, and a language the CI does not run (it runs Python: with `--lang ts` none of the reports is written until
its steps are replaced). `--floor CLASS` writes `classes: {floor: CLASS}` (`brain classes`; `secret` is refused) and
`--residency` the floor `resident`; the floor is checked against the brain's own stores, since `brain check` refuses a
store under its project's floor: a floor above one of them (with the engine's templates, the repo is `private`, memory
and the decisions `confidential`, the machine's stores `sealed`, so `confidential` and up, `--residency` included) is
refused by the plan, naming the stores and the floors they hold: declare them at that class first (`config.json`
`classes.stores`), then raise the floor by a PR. `--personal-data` adds the privacy rows (`sw-privacy-by-design`,
`sw-retention`, `sw-erasure`, `sw-crash-reports`) to its standards selection's `include` (merged into an include the
template writes; a registry shape it cannot merge into is named by the plan and refused by `--apply`), required from
its first stage. The plan shows the tools with their reports and commands, the standards rows the selection makes
required at its stage, those its tools run and those whose check does not cover its language; a re-run in the folder
that holds the brain shows what the answers change (language, each slot's tool, report and format, floor, include)
and writes nothing.

Its third slice (`wi-brain-project-wizard-pack`) plans what the answers propose beyond the registry: the typology packs
its kinds meet (`brain typologies packs`: `software` for a code product, `research`) and their parts, then its agent
files. For each pack, the step that takes it (`source/packs.yaml` gains it `from: engine` with `projects: [NAME]`), its
procedures and MCP servers, the guards it turns on (the core's guard hook runs them; `brain permissions --project NAME`
lists the effective allow / ask / deny list), the standards profiles its selection does not meet (a sub-profile meets
its entry's: `cli` meets `software`'s), and its judgement: its clauses of done, one-way doors, roles and gates by
stage, which no script checks, written by `brain init` into the project's `CLAUDE.md` as a section « What it produces »
(each text one line of literal Markdown: no markup, no `@path` import, no nested list; a folder's own `CLAUDE.md` is
kept and gains no section, and an `AGENTS.md` that `brain render` did not write is kept, its step skipped). Then the core's hooks, the template's CI workflows, `CLAUDE.md` and
`AGENTS.md`. With `--apply`, after `brain init`'s files, each part is a brain command run in order and logged as the
owner's step in `<BRAIN_HOME>/ledger/setup-<month>.jsonl` (`via: project-new`, `brain init`'s files the first row):
`brain --root DIR typologies propose NAME --apply`, `brain --root DIR render --target claude --write` (the marketplace
with each pack's plugin) and `brain --root DIR --project NAME render --target agents --write` (`AGENTS.md`, its
`CLAUDE.md` last). A step that fails does not stop the next (each reads the brain again): the run exits 1 and names
the commands that re-run what failed; a step with nothing to write is skipped and says why. In a folder that holds
the brain already, the same parts are planned against it (its packs taken or not, its rendered files current or not)
and nothing runs: the steps left are listed as the owner's, by a branch and a PR of that brain, and `--apply` exits 2
while any is left, saying what is left.

`brain project add NAME (--read | --existing DIR [--store PATH] | --template T --dir DIR | --tracked [--repo DIR]...)
[--parent NODE] [--floor CLASS] [--title TEXT] [--profile P] [--kind K]... [--stage S] [--team] [--interactive] [--no-notes] [--apply]` registers a project in a brain's `projects.yaml` (`wi-brain-project-add`),
a plan then `--apply`, instead of a hand edit of the file:
- `--read`: a project the brain reads and never writes (its entry: `title`, `access: read`, `parent`, `classes`);
- `--existing DIR`: an instance that has its own brain, registered without a copy: its `root` and `stores` when
  `--store` names another than `notes/graph`; a folder without that store, or the root of a registered project, is
  refused;
- `--template T --dir DIR`: a new project's brain written first by `brain init DIR --template T --name NAME` (its own
  plan in the plan; with `--apply` a logged step), then registered as `--existing` would; refused on a machine without
  its pointer, which `brain init` would point at the new project;
- `--tracked [--repo DIR]...`: a project whose backlog, journal and decisions live in this brain while its code lives
  in a repo of its own, which can then be opened without holding any of them (`wi-brain-tracking-in-brain`). With
  `--apply` its folder `projects/NAME/` is written in this brain, never over a file: `graph` (a new store, by
  `research_graph init`, with this brain's default schema), `decisions.md` and `journal.md`; then its entry: `root: .`
  (it shares this brain's root, so its records and its decision queue are this brain's), `stores`, `journal`,
  `decisions`, and each `--repo` under `repos`, relative to the registry's main checkout. `brain --project NAME item
  add`, `journal add` and `adr new` then write there. A folder `projects/NAME` that holds files is refused, as is a
  `--repo` inside the brain; `--store` and `--team` are not taken.

A root is written relative to the registry's main checkout (the registry outlives the worktree it is edited in) and
checked to read back to the folder from the worktree too; it is written absolute when no relative path does, and a
folder inside the worktree is refused.

`--parent` places it in the scope tree (a container of `scopes.yaml` or a project), `--floor` writes `classes: {floor:
CLASS}`, and the plan says what `public.deny.repos` gains when `public.deny_from_tree` is on. Before writing, the
registry as it would be is checked by `brain check`'s own registry and tree checks: an error the entry would add (an
unknown parent, a type that does not accept it) refuses the write, one already there is left to `brain check`. The
name is an id of the tree, kebab-case from a letter and new among the projects and containers. The entry is appended
at the end of the file, its comments, order and line endings kept (a file whose end does not take a block entry, a
flow mapping or a document end marker, is refused), and the write is logged as the owner's step in
`<BRAIN_HOME>/ledger/setup-<month>.jsonl`, as `brain init`'s steps are. The registry is the one at `--root`, else
`$BRAIN_PROJECTS`, else the nearest `projects.yaml` above the current folder, never the pointer's brain from another
folder; its config.json and scopes.yaml are read beside it, whatever `$CLAUDE_BRAIN_DIR`, `$BRAIN_PERSONAL` or
`$BRAIN_CONFIG` name. `--project` is refused: a brain's registry changes by a branch and a PR of that brain, so run it
in a worktree of it, then `brain sync` and `brain check`.

When the brain has a notes home (« The notes home », below: its own config.json's `knowledge.path`, else its
registry's `kind: knowledge` entry, never another brain's), the plan also shows the project's map there,
`maps/NAME.md` (`type: map`, `scope: [NAME]`, its id `n-map-NAME`), and `--apply` writes it after the entry, through a
temporary name, never over a file (`wi-brain-project-add-notes`). The project gets a map, not a folder: the notes
home's folders say the lifecycle and the class, never the subject, and a note joins the project by its `scope`. The
step is optional: without a notes home, or with `--no-notes`, the plan says why there is no map; a map that cannot be
written leaves the entry registered and says so. The owner commits the map in the notes repo.

**The qualification** (`wi-brain-project-add-spheres`, spec-brain-product-lifecycle 3.10): the plan asks five
questions, each a setting of the Brain, and names each one left unanswered with its option; `--interactive` (`-i`)
asks those the options leave, in the terminal (an empty answer leaves one unanswered), never through a model, once
the options are checked (nothing is asked to be refused then); without a terminal, or when its input ends, it writes
nothing and says so:

| Question | Option | Written to |
|---|---|---|
| 1. its purpose and audience | `--profile maker\|client\|startup\|internal\|open-source\|research` | `lifecycle.profile` |
| 2. what it produces | `--kind K` (repeatable, ids of `brain typologies`) | `lifecycle.typologies` (its items' clauses of done) |
| 3. its stage, the entry point | `--stage S`: a lifecycle stage, or a standards stage read as one (`mvp`: `build`) | `lifecycle.stage`, with `since` the local day it is written |
| 4. its criticity | `--floor CLASS` | `classes.floor` |
| 5. who works on it | `--team`, with `--template` (`brain init --kind team`) | the new brain's `identity.kind`; an instance's own `config.json` is shown, never written |

A read-only project takes only its criticity, `--floor` (its entry holds `title`, `access`, `parent` and `classes`
only; its own sessions answer the rest): another answer with `--read` is refused, as is an unknown kind or stage. With
`--template`, `brain init --stage` takes the standards stage the entry's stage reads back as (`build`: `mvp`,
`launch`: `v1`, `grow`: `scale`, `explore`: `prototype`; another stage keeps its default, and the plan says so), so the
standards and `lifecycle.stage` agree. `brain check` reads the entry's `lifecycle.stage` against the catalog's stages
(a standards stage written there, `mvp`, is named with the stage it reads as), `shape` against `living` and `finite`,
`profile` against the six profiles: an unknown value is a note; under config.json `projects.lifecycle_strict: true`
(optional, off by default: a refusal 0.6.0 adds) an error in strict mode (CI), as an unknown typology is.

It also writes `<BRAIN_HOME>/personal.json` when the machine has none, so that the hooks and commands run from any
folder find this brain. The brain is the owner's private repo: push it to their own account, never to a public one.
A team uses `--kind team` (and `--tenant ID` for a hosted brain). The step-by-step guide from an empty machine is
[`docs/install.md`](../../docs/install.md); the pilot's is [`docs/pilot.md`](../../docs/pilot.md).

Claude Code gets the hooks, the guards and the injected rules from the brain's own folder: `claude plugin marketplace
add <the brain's folder>` once, then `claude plugin install brain-core@brain`. The rendered files are never edited by
hand (`brain check` refuses them); after an engine upgrade, `brain sync` renders the plugin again. A rendered file
that already exists and differs is kept by `brain init` and named (`brain render --target claude --write` replaces
it). config.json names no `adapters.claude.source`, so the installer's marketplace steps (a GitHub marketplace) stay
off.

## The owner's queue

`brain queue` lists what waits on the owner: decisions, actions only they may do, permissions an agent lacked. It is
ranked at zero token by what each entry holds up, in three bands: **now** (blocking, the critical path, a P0 or a
deadline within 2 days), **this week** (a P1, a slip on a milestone, a deadline within the week, a milestone within 14
days) and **when you can**. Within a band, the owner's own order first (`brain queue order ID N [--band B]`,
`--clear`), then a score whose terms `brain queue --explain` shows:

| Term | From |
|---|---|
| priority | the highest priority among the open items and milestones it holds up (P0 8, P1 4, P2 2, P3 1) |
| count | how many it holds up, 0.25 each, at most 3: many P3s never outweigh a P1 by number |
| slip | the critical path's slip per day of waiting, from the last `brain forecast` (its saved `latest.json`) |
| milestone | how near the nearest held-up milestone's p50 is |
| deadline | a stated deadline (the DDR's `due`, `brain queue add --due`; or a `due`/`deadline` prop of what it holds up): 12 overdue, 10 within 2 days, 6 within the week, above any count |
| effort | the owner's minutes (`--minutes`; a decision's reading time), a quick one a little higher |
| age, blocking | the days it has waited (at most 2), and 4 for a blocking one |

The same bands show in `brain status`, the cockpit's queue panel (a Band and a Score column, filtered by band, sorted
by band, then the owner's order and the score; or by the score alone across the bands: s, a click on Score, or
`brain tui --sort queue:score`) and the morning batches (`brain decision batch --zen`: the band now always in the session). A denied tool call
expires once every session it was refused in is archived or gone in the Claude desktop app.

A session's question to the owner left unanswered (its wrap-up's ask, an open question tool, a closing question, with
no message from the owner since: `brain.asks`) is an entry too, `ask-...`, a decision (an action when it falls in an
owner-only category), blocking when the session stopped on it, from the transcripts of the last `--days` days: live
and archived sessions alike, since an archived session's question is the one nothing else keeps. It is gone once the
owner answers in that session, or with `brain queue done ID`. `brain next` ends with the same questions, counted, the
oldest three named (`--json`: `session_asks`). With config.json `guards.archive_waits` on, the guard refuses to archive
a session while it waits so (docs/guards.md, « The archive gate »).

A message addressed to the owner (`brain msg send --to owner`, [docs/messages.md](docs/messages.md)) and not handled
is an entry too, `msg-<the message's id>`, a decision (an action when its subject falls in an owner-only category),
read from the inbox cache (`<BRAIN_HOME>/stream/inbox.json`: headers only, no git), in the project its `project`
header names, else its brain's, else outside, holding up the item it names, its thread named; its subject, thread,
item and sender's seat are screened like a body (the secret scan and the owner's guard): one held back is said so,
never shown (wi-brain-msg-header-screen, wi-brain-msg-clear-headers-screen); the cockpit's queue panel shows it the
same. `brain msg ack ID` takes it out on every machine; `brain queue done` refuses it and names that command
(wi-brain-msg-owner-queue).

`brain queue add --blocking` says that it holds up work: it is sent through the notification channels at once
(`brain notify`), as a blocking decision is.

`brain queue add` writes the action or the permission as a DDR whose id is unique across the registry: `ddr-<date>-`,
the project's name, then the title's slug (`ddr-2026-12-07-beta-ada-s-alone-install-install-ps1-apply`), so that
two projects putting the same command to the owner on one day (the guard's « Ada's alone (install): install.ps1
-Apply », by `--guard` or by the hint's `--title`) never share an id, which the registry's check (`brain check --all`)
refuses. A name that would be ambiguous, the start of another registered name or started by one (`lab` and
`lab-notes`: « Notes: x » asked in the one and « x » in the other would read alike), gets the name and a short hash
of it (`lab-3953f9`); a folder outside the registry, whose name two folders may share, its name and a short hash of
its path. `--slug S` names the id as given (`ddr-<date>-S`). `brain decision ask` and `brain record ddr --title` build theirs the
same way. The ids written before are kept as they are: a DDR is an
append-only record (`wi-brain-guard-ddr-id-scope`).

The views name the owner by `identity.display_name` (else `identity.owner`): the queue's title is « Ada's queue », or
« File d'Ada » with `"lang": "fr"` in `<BRAIN_HOME>/tui.json`'s settings (or `$BRAIN_LANG`), and « My queue » when no
one is named; `settings.titles` there gives any panel a free title (the settings tab edits both). `identity.owner` stays the id `--by` writes and the
stores declare.

What waits on the owner reaches the queue only as a field: an item's `props.open` (a question), its
`props.external_blocker` (a gesture of theirs) or a pending DDR that names it (a choice). `brain check` warns, never
fails, of an open item whose title or text props say it waits on the owner while none of those carries it
(`brain.ownerwaits`): « waits on Ada's install », « blocked on the owner », « pending Ada's answer », « until Ada
signs », « once Ada pushes », « a session Ada runs », « Ada still has to confirm », « left: Ada », and in French
« attend … Ada », « en attente de … du propriétaire », « bloqué par Ada », « dès que Ada », « Ada doit » (a straight
or a typographic apostrophe alike). The owner's
names are `identity.owner` and `identity.display_name`; « the owner » always counts. The line gives the `brain item
set ID external_blocker=...` (or `open=...`) that records the wait. Left alone: a closed item, the props that record
a past call (`idea`, `validated`, `priority_reason`, `size_reason`, `created`, `decided*`, `answered*`, `split*`,
`reframed*`), quoted text (« », “ ”, "", backticks), a noun (« a wait on the owner ») and a compound
(« waiting-on-Ada time »), and the owner named as who decides in general (« with Ada's go », « Ada decides »). A
sentence that matches and is no wait (history, a condition to come) is marked once: `brain item set ID
owner_wait_checked="DATE: why"`.

### The owner's answers: one writer per batch

The session that asks the owner records the answers, in one PR per batch (wi-brain-answers-lane):

1. `brain decision batch --json` prints the questions for Claude Code's question tool, and writes each one (its text,
   header and labels, the DDR's id, the session) to `<BRAIN_HOME>/ledger/asked-<month>.jsonl`.
2. When the tool returns, the capture hook ties each answer to the DDR its question came from (the id a repeated
   question carries, else its text and header, else its header and labels among the questions this session's batch
   printed) and writes it to `ledger/answer-<month>.jsonl`: the answer exactly as the tool returned it, the labels it
   names (the DDR's own, `(Recommandé)` dropped; a multiple choice is the tool's list of labels, or the labels joined
   by `, `, the rest of it the owner's text) and the owner's notes. A label the session shortened in the tool, which
   names no option, is kept `unmapped`, never the owner's text. A question the owner did not answer (they sent a
   message instead: the tool's « [User did not answer this question… » placeholder) is no answer: nothing is
   captured. A question the session wrote by hand stays an ad-hoc DDR of the capture (pending when unanswered).
3. `brain decision answer --captured` records this session's captured answers: a worktree of the project's main
   checkout on `claude/answers-<stamp>` from origin's default branch, the answers written, `brain refresh --offline`,
   one commit, one PR (`gh`), then merged; when the merge is refused because main moved, it merges main, refreshes
   again, pushes and retries (`--retries`, default 3; `--no-merge` stops at the PR). The commit holds the DDRs it
   answered and nothing else: whatever else the refresh rewrote (a view, a rendered plugin file, `contract.txt`, a
   generated graph file, another DDR) is left out of it, and put back but for the views. It refuses before anything
   is written when the running engine is not the `engine.pin` its refresh checks, naming the `config.json` it read
   (`$BRAIN_PERSONAL`'s checkout, which may have a pin to pull). An asking branch behind the default one is recorded
   on all the same. An answer whose DDR the default branch removed or renamed cannot be recorded there, and merging
   that branch would not help: that one alone is said, its DDR named and the answer given repeated, the command exits
   non-zero, and the capture is retired, the answer kept in its ledger line (ask it again on the DDR that replaces
   it). A run stopped for another reason says that reason alone and leaves it captured; so does a removal that git
   could not confirm (« not on the default branch yet »). A record that conflicts stops it. A
   decision answered meanwhile is left (`--again` replaces it). A
   capture names its DDR by its full id: one neither the default branch nor the asking checkout holds yet (asked on
   a branch not merged, recorded from elsewhere) is left captured and said, the others recorded; a DDR whose id
   merely contains it is never answered instead.
   A capture with no answer (an older engine's placeholder rows) or an `unmapped` label is refused, listed and
   retired (`ledger/answer-recorded-<month>.jsonl`, `retired`); so is a stale one, older than the answer the DDR
   already holds (answered by hand or by `--batch` meanwhile), `--again` included. An older capture of a DDR whose
   later capture was recorded never comes back. An answer captured before a low-stakes deadline replaces the
   default another branch's refresh took meanwhile. The command prints the retired captures (« retired, never
   recorded », each with its reason; `--dry-run` marks the refused ones and says where each answer would go) apart
   from the decisions left because they are no longer pending (« not pending, left », which `--again` replaces).
   When the command runs in the asking session's own checkout (a checkout of the project's repo, a worktree or the
   main one, on a branch other than the default one), each answer goes where its DDR lives, in one run: one whose
   DDR only that checkout holds (asked on its branch, not on the default branch yet) is written there, refreshed,
   committed on that branch and pushed (to its upstream when it tracks one other than the default branch), with no
   PR of its own (that branch's PR carries it); one whose DDR the default branch holds takes the flow above, judged
   on the default branch's copy (answered meanwhile, stale, a default taken). A checkout with uncommitted changes is
   refused, so the commit holds the answers alone; a failure before that commit puts the checkout back exactly as it
   was (nothing recorded there, the captures left for a rerun); a failed push keeps the commit, prints git's message
   and exits non-zero.
4. `brain decision apply [ID]... [--spec S] [--title T] [--date D] [--write] [--json]` applies the answered decisions
   (the ids given, else every answered one, `--spec` keeping those that name a spec) at zero token but the prose
   (brain.answerapply): the ADR appended to the decision log, titled `<who>'s answers of <day> to <CODE-1> to
   <CODE-n>` (the codes the DDRs' titles start with, `VIZ-1`), its Context the questions with their DDR ids and
   specs, its Decision each answer with its option's consequences and the owner's own text, its Why and Revisit if
   left TODO for the session to write; a `decided_by` edge from each item a DDR names to that ADR and the item's
   `props.decided_<date>[_<code>]` (who, the ADR, the code, the answer); the answers table (Question, Answer, Applied)
   inserted into each spec the DDRs name, at the end of the section that first mentions the first code (outside a code
   fence), else of the last section whose heading says « question », else at the end of the spec's file; then each
   DDR acknowledged (`brain decision ack`: applied in the ADR, its items and the spec's section) and archived. The
   plan first, `--write` applies it in that order; a DDR not answered is refused, an item or a spec the store does not
   have is said and left out. A brainstorm's asks, captured answers and applied ADR thus travel in its own branch's
   PR.

An answer recorded by hand (`brain decision answer ID CHOICE`, or `--batch`) settles the question tool's capture of
the same DDR (any session's, this project's): the capture of the same answer is marked recorded (no PR), one of
another answer captured before it is retired (superseded), so `--captured` never proposes either again, nor writes it
from the default branch while the answer by hand waits on a branch; a capture of another answer made after it (the
owner answered again since) is left for `--captured`. `--dry-run` there prints the DDR as it would be written (with
`--batch`, each answer) after every check, and writes nothing: no DDR, no view, no ledger row.

`--batch` is strict: a value is an option's exact label (any case, `(Recommandé)` ignored in the answer and in the
DDR's own labels) or its number, a JSON number (`2`, not `"2"`); two options that the marker alone tells apart are
refused by their label, and take the number. A shortened
label is refused with the label it shortens, and the owner's own text is marked as such, `{"other": "..."}`. Its file
may start with a BOM (UTF-8, or UTF-16 from Windows PowerShell's `>`). In an agent's session (`CLAUDECODE`),
`brain decision answer`, `--batch` and `brain record ddr` (an answer by `--id ID --answer/--other`, or one a `--file`
adds or changes) record only an answer this session's own question tool captured: an answer relayed by a message is
never recorded; the session that gets it applies it and acknowledges it (`brain decision ack`) once the asking session
has recorded it and the mid-session announce names it. The owner's own terminal records anything.

### Decisions by default, then reviewed

`brain decision ask --low-stakes` marks a decision whose recommendation the asking session may apply at once,
provisionally (wi-brain-decision-default): the DDR gets `default: {option, after}`, `after` 24 h from the ask. The
owner may answer it as any other; without an answer, `brain refresh` (before it writes any view, so that the records'
graph and the kanban show it answered) or `brain decision defaulted --apply` records the recommendation as its
answer, `by: default`, `via: default`, at the deadline, and the hooks announce it with « by
default »; a DDR whose answer the question tool captured on this machine before the deadline stays pending for
`brain decision answer --captured`. The mark is refused, at the ask and by `brain check`, on a decision whose text
(the recommendation's why and the linked ids included) names keys, money, accounts, visibility, publication, rules,
arming or scheduled tasks (`brain.defaults.REFUSED`, by words, inside `-`/`_` compounds too, and amounts such as `40€`
or `$50`: a false alarm only keeps the decision with the owner; `brain check` applies it to pending DDRs, never to one already answered). A stamp without a zone is read as UTC. `brain
decision defaulted` is the owner's review list (the defaults to review, the provisional ones, the reversed ones:
answered otherwise than the default after the deadline; `--seen` marks them read, from the owner's terminal only,
and checks every id it names before it marks any (with `--apply`, the defaults due are taken first and stay taken
when an id is refused); with `--all` it takes full ids, each marked in the one project that holds it;
`--apply` and `--seen` never write a main checkout on main or master unless `--on-main`, as `brain refresh`), with a
line in the morning batch (`brain decision batch --zen`) and in the cockpit's queue panel (`brain tui`); any default is reversed with `brain decision answer ID
<option> --again`.

### The queue as a contract, and the focus ledger

`brain queue --json` is a contract for a program that reads the owner's queue, a focus timer's connector say
(wi-brain-queue-json-contract): each project's document carries `v` (1) and each entry its `project`, and
`schemas/queue.schema.json` names the keys that keep their name, type and meaning under that `v`: `id`, `kind`,
`title`, `minutes`, `due` (a date a person stated, never a forecast), `band`, `score`, `item` (on an item prop's
entry), `how`, `held[].p50` and `project`. With `--all` (or `--scope`) it prints a list of these documents, one per
project. A reader ignores any other key: the TUI's own keys may change; an additive key keeps `v`, a rename, a
removal, a retype or a new kind or band bumps it ([docs/formats.md](docs/formats.md#external-formats)).

The way back is `brain focus record` (wi-brain-focus-record): a focus timer hands it one session outcome as a JSON
object with its `event_id` (on stdin, or `@FILE`), and the engine appends it **once** to its focus ledger,
`$BRAIN_HOME/ledger/focus/<yyyy-mm>.jsonl` (the month it is recorded), with `v` and `recorded_at` first and every other
key of the outcome kept as given. A replay of the same `event_id` (an outbox flushed twice, a retry after a timeout)
appends nothing and exits 0 (`duplicate`; `--json` prints `{"v", "event_id", "status", "file"}`), so the timer marks it
delivered; an outcome that is not valid exits 1 and writes nothing. The line is one write under the folder's lock,
synced; `index.json` beside the months lists the ids recorded, a derived file: each call first reads what the months
hold past it, so an outcome appended by a call that died before writing the index is never appended twice. The
engine closes nothing from an outcome (the owner's gesture stays theirs); what reads the ledger (active time per item,
the queue's minutes calibrated) is a reader of its own.

```bash
echo '{"event_id": "0192f1c2-7a3b-7c4d-8e5f-0a1b2c3d4e5f", "task_id": "...", "outcome": "completed"}' | brain focus record --json
```

## Parallel sessions

Zero-token commands for many sessions on one brain ([`docs/merge-driver.md`](docs/merge-driver.md)):

- **`brain merge-driver`**: a local git merge driver for the paths `.gitattributes` gives `merge=brain` (`brain init`
  writes them): a generated view keeps one side and is marked for `brain refresh`, the journal and the decision log
  are unioned in date order, the graph's edges and a CHANGELOG's Unreleased section are unioned, the other graph YAML
  is merged by id, anything else as git would. The installer defines it in the personal brain's git config
  (`brain merge-driver install --apply`); `brain merge-driver replay` merges a repo's past merges again with and
  without it. A driver that cannot run falls back to git's own `merge-file`, so ours is never left without its
  conflict markers, and `brain sync` brings an earlier engine's driver line to this one (`brain.mergedriver`).
- **`brain prepush install`** (wi-brain-main-prepush-guard): the guard of a harness without Claude's hooks, a
  `pre-push` git hook (a POSIX shell script: git and sh, never the brain command) in each repo's hooks folder
  (`git rev-parse --git-path hooks`: `core.hooksPath` honoured, shared by its worktrees). It refuses a push to `main`
  or `master` (an update, a creation or a deletion) and a non-fast-forward update of any other ref, except under
  `refs/claims/` (the claims' compare-and-swap); a new ref and the deletion of another pass. Without `--apply` the
  plan; another tool's `pre-push` hook is never overwritten, nor a hook that is a link written through (exit 1; it says where the link leads when that is missing or a hook of the brain's). The installer runs it on every clone the brain
  writes, and `brain init` in a new brain that is already a git checkout; the memory sync's own git folder is left
  alone (it moves its `memory/<machine>/<date>` branch with a lease). `git push --no-verify` skips a client-side
  hook, hence the audit: `brain check --history [--since DAY]`, on the merger, flags each first-parent commit of the
  default branch since DAY (30 days back by default) that is neither « Merge pull request #N » nor a squash naming
  its PR (« ... (#N) »), exit 1 (`brain.prepush`).
- **`brain views`**: one writer of the generated views ([`docs/views.md`](docs/views.md)): a branch need not commit
  them (`brain views --unstage` after `git add`, `--reset` before merging the default branch), `brain check` warns of
  a stale one on the default branch (fails under `config.json` `views.strict`, the owner's opt-in; a `views:` line
  elsewhere), and `brain views --write --commit`, in a
  worktree at the default branch's tip after each merge, regenerates them, checks them by the default branch's rules
  and commits them, never from a HEAD that lacks that tip (`brain.views`); what a run whose check failed wrote is
  still committed by the next run. `brain views --pr` is the merger's step end to end, from any checkout: a worktree
  of its own at the tip, the writer, its PR opened and merged at its head, again from a moved tip; `brain ship --run`
  and the answers lane run it after their merges, and their own commits carry no view.
- **`brain merge-check`**: after `git merge origin/main`, the base fetched again and nothing main brought since the
  merge base lost: the lines main added to the journals, decision logs (and their fragments), edge files and CHANGELOGs
  (as content, in any order), the fields main alone changed on the graph's nodes (one the branch changed too is listed
  apart, to check by eye, and fails nothing, but for what main alone added or changed inside it, and for one whose
  merge holds the merge base's value again; one the branch moved on after the merge is by eye too), the nodes main has (a
  removal by the branch passes; a node or an edge moved to another file of its store is followed there); exit 1 when the
  branch is behind or lost something. The push guard `merges:stale` runs it on each pushed branch whose merge of main is
  not on the remote yet, against a fresh main, and refuses a file the merge resolved against a main that has moved on it
  since (docs/merge-driver.md).
- **`brain gate`** (brain.gate): the pre-push checks of a branch in one call, before `git push`: clean (nothing left out
  of HEAD, untracked files included), `brain merge-check` against the base (`--base`, origin's default branch by
  default; a remote one fetched again; a branch behind it is told to merge it only for a conflict, a file both sides
  changed or the push guard's rule: merely behind, it passes and is told so), the review's stamp for HEAD with no
  finding open but a low filed as an item (none for a change whose every file config.json `merge.repos.<owner/name>.review_exempt` covers), a graph
  store's views regenerated and checked (`brain refresh --offline`; a file it rewrote fails: commit it), `brain audit
  --diff` (0 NEW, 0 LEFT), the public check's stamp for a public repo's HEAD (`brain check --public --history` when it
  has none), in the engine's repo the contract check its CI makes (`brain contracts check` from the merge base: a
  changed contract with no `Contract:` line, in a commit or in the open pull request's body, is told and fails nothing
  here; the CI's check fails without it) and the targeted tests (`brain test --changed`, `--strict`). Each step runs
  even when one before it failed (`--fail-fast` stops; `--skip STEP` skips one: INCOMPLETE, exit 1); its log goes to
  `<temp>/brain-gate/<run>/<n>-<step>.log` (or `--logs DIR`; the newest 20 runs kept) and three lines answer: what
  passed (and the logs' folder), what failed and why, then `to see:` what a passed step has to tell, the next command.
  Exit 0 only when every step that applies passes; `--python` runs the tests and `-n N` gives them xdist workers (the
  brain steps run with the engine running the gate); `--json` for the report. On a branch of a repo with a graph store
  the views stay out of the commits ([docs/views.md](docs/views.md), `wi-brain-lot-views-unstaged`): the clean step runs
  `brain views --unstage` on the views `git add` staged and fails on one still staged, a view changed in the working
  tree only is no change left out (nor one refresh rewrote), the views the branch committed since the base are named,
  and a branch that has to merge its base is told `brain views --reset && git merge BASE`.
- **`brain merge-ready PR`**: the merge gate, before `gh pr merge`: the PR open and not a draft, main not moved under
  a file it touches since their merge base, `brain merge-check` on a head that merged main, every CI check green on
  the head (one failed blocks at once, unless a newer run of the same event, for the same PR, has that check green on the
  same commit: left out, and said; one still running, nothing else blocking, is awaited for config.json
  `merge.ci_wait_seconds` at most, default 2700, read again every `merge.ci_poll_seconds`, default 20, then blocks
  naming it; a head that changes meanwhile blocks; `--no-wait` blocks at once; a repo whose config.json `merge.repos.<owner/name>.ci` is false and whose head reports none: a `local`
  block only `brain ship`'s local checks answer), the review's stamp for the head (or its `brain/review` commit status) with no finding open but a low filed as an item (none for a PR
  whose every file `merge.repos.<owner/name>.review_exempt` covers: records, docs, views), the public check's stamp
  for a public repo, whose range must hold every commit of the PR beyond its base (none such on this machine: the gate
  runs the check itself on those commits and stamps the head), nothing private in the PR's title and body (a private repo's: no secret, names allowed), and,
  with claims on, no earlier open PR naming an item its changelog fragments name (`same-item`, « One item, one open
  PR »); exit 0, a stamp and the head to merge (`gh pr merge --match-head-commit`),
  else the list of what blocks
  ([`docs/merge-driver.md`](docs/merge-driver.md)). `--test` also merges the PR onto the base as it is now, as GitHub
  does, and runs `brain test --changed --strict` there in a scratch worktree.
  `--with PR...` checks PRs merged together: each through the gate, then all merged on the base by `git merge-tree` with the repo's merge driver, the merge order and the PR GitHub
  will see conflicting said, the tests `brain impact` chooses for the set (run by `--test` in a scratch worktree),
  and a stamp per head naming the set.
- **`brain ship PR`** (brain.ship): the local merge queue. The session queues its PR (`<BRAIN_HOME>/ship/queue.json`,
  once per repo and number, its place said) and stops; `brain ship --run`, the merger, takes the lock
  `<BRAIN_HOME>/locks/ship.lock` (one merger per machine: exit 1 and the holder when another runs; a lock whose pid is
  gone is broken) and ships the queued PRs in order: the merge gate (`brain merge-ready`'s own checks, `fresh`
  answered by the catch-up, and a no-CI repo's `ci` by the merger's own local checks; a CI check still running on the
  head awaited as `brain merge-ready` awaits it, `--no-wait` refusing it at once; a fork PR, or a branch that is
  the base, refused), main merged into the PR's head in a
  scratch worktree with the merge driver, the views regenerated once and `brain check`, `brain merge-check`, the
  targeted tests (`--strict`). A caught-up head is a new head, gated like any other: the public check's stamp before
  its push for a public repo, its CI awaited (none for a no-CI repo), the merge gate again with nothing waived (its
  review carried only when
  it is git's own merge of main into the reviewed head). Then `gh pr merge --match-head-commit` and the PR read back,
  and, with claims on, the claims of the items its merge closed released (« The release on merge »).
  A PR that fails is marked with its reason and the next goes on; every `--batch N` PRs merged per repo and base (5),
  the full suite runs once (unless a proof of the run passed the whole of it on the same tree), a confirmed bisection
  names the culprit when it fails, and the base's PRs wait until
  `brain ship --run --force`. `brain ship --list [--json]` shows the queue, `brain ship --run --dry-run` the plan.
  The merger is a command:
  starting it as a service is the owner's decision ([`docs/merge-driver.md`](docs/merge-driver.md), « The merge
  queue »). **One merger across machines** (central mode, `brain.merger`, wi-brain-ship-lock-repo): config.json
  `merge.merger` names the machine that merges (as `brain.machine` names it). On every other machine `brain ship PR`
  writes a ship request instead of queuing (the label `brain-ship` on the PR, made once in the repo), `brain ship
  --run` refuses to start, `brain merge-ready` warns that the merge is the merger's, and the guard refuses `gh pr
  merge` (`merges:merger`). The merger's `brain ship --run` first queues the open PRs labelled `brain-ship` of each
  GitHub repo of the registry it has a checkout of (a new one; a failed or refused one again once the PR changed
  since), then ships as above. Without `merge.merger`, each machine merges as before. **A merger per repo**
  (wi-brain-merger-per-repo): `merge.repos.<owner/name>.merger` names the machine that merges that repo, before
  `merge.merger`; so one machine runs the engine's train while another merges the brain's own repo. `brain ship PR`
  and `brain merge-ready` judge by the PR's repo, the night holds a PR its machine does not merge, `brain ship --run`
  starts on a machine some repo names (a queued PR of a repo merged elsewhere refused, naming its merger) and reads
  the ship requests of the repos it merges. The guard still reads `merge.merger` alone.
- **`brain lot check [SESSION] [--branch B]... [--keep B]... [--repo-dir D]... [--scratch GLOB]... [--lot NAME]
  [--offline] [--json]`** (brain.lotcheck): whether a finished lot (a session a coordinator started; default: this
  one) can be archived, read only. From the desktop app's file of the session (its worktree and branch, the branches
  it wrote, its PRs) and the repos it touched: each worktree on a lot branch clean (a detached one's commits on a
  remote branch), each branch with no PR open (the PRs of that repo's origin, by gh, else as the app last saw it,
  `--offline`), no commit neither pushed nor in the default branch, and merged (a PR merged, or the default branch
  holds its tip) or kept on purpose (`--keep`). A repo's default branch and its main checkout's never count. « ready to archive » (exit 0) lists what to remove (`git worktree remove`, `git branch -d`, the scratch
  folders `--scratch` names, `{lot}` the lot's name), else what is left (exit 1); 2 when the session is not found.
  A worktree the night's queue names stays, with its branch, and is said.
  Nothing is removed or archived: the archive stays the app's tool, the coordinator's, under the owner's standing
  permission once the work is merged and verified, and never for a session that is running.
- **`brain collisions [--all] [--frontier] [--stale] [--json]`**: the files each open branch and worktree changes,
  crossed with each startable item's predicted surface (its features' CodeRefs, its module, the files it names): the
  items that can start now, and those that wait on a branch and its session. A branch or worktree idle 7 days (no
  commit on its tip, no uncommitted file written since) with no live session is hidden from all of it behind one
  count; `--stale` shows it again (`brain tidy` proposes the removals; `--json` lists them under `stale`). The branches of
  the projects the store hosts are read too (`docs/merge-driver.md`). The files the
  merge driver resolves are no collision where the repo's git config defines it; a renamed file counts by both its names.
- **`brain brief ITEM [--class C] [--budget B] [--coordinator ID]`**: a sub-session's brief from the graph: the item
  and its subgraph, its prerequisites still open or not released yet (read as `brain next` reads them), for a brainstorm
  (its title starts with the word, or its id ends with `-brainstorm`) its context (`python -m brain.speccontext
  <item|words>`, which also runs alone: the lessons, the backlog's neighbours, the features, the vision's parts and the
  decisions in force), its collisions, the class's model and effort (config.json `brief.classes`), the budget, the cost
  estimate, the model of each agent role (config.json `brief.agent_models`, default `verify` on `sonnet`), while `usage.guard.wave_quota` is set the streams that fit now for the coordinator (its live streams
  under `max_streams`, the streams at the item's estimate under `ask_over_pct` at the week's reset), the coordinator's
  id (`--coordinator`; else, for a lot that briefs its own task (the item on its task's first line, as when it
  refreshes its brief) and started no session itself, its live parent from `brain sessions self --parent`; otherwise
  the session's own id, as it coordinates the new lot, with a warning when it is such a lot whose live parent is not
  known on this machine), what to
  do after the merge (the close-item procedure's step 5: the session that
  merges its own PR archives itself once the main checkout is pulled, the note written and its report sent; a
  coordinator archives a child whose report says merged and verified without asking again; never another running session
  or one with uncommitted or unmerged work; the owner's app setting `auto_archive_inactive_days = 7` as the
  token-free net; config.json `brief.after_merge` replaces these lines), the invariants and failure modes to test
  (one line per surface kind the item touches, then its `props.invariants`; `brain review prep --item` hands the
  same section to the review), and the definition of done and the never-list read from the owner's rules. With
  claims on (config.json `coordination.claims`), the item's claim and the `brain claim` line the lot runs first; exit
  1 for an item another worker holds, exit 2 when the claims cannot be read (fail closed; « The planner reads claims »).
- **`brain review prep [PR | BASE..HEAD] [--item ID]`**, **`brain review stamp HEAD`**, **`brain review check HEAD`**, **`brain review rounds PR`**,
  **`brain review score [--wave W]`**: the review
  a session runs on its own PR before it reports ([`docs/review.md`](docs/review.md), `brain.review`). The packet
  (the diff, the touched files at the head, `brain audit --diff`'s output, the lenses its surfaces call for) is
  gathered at zero token; the lens agents and two skeptics per distinct finding read it; the stamp, keyed by the
  head's full sha, keeps the counts (given, or with `--note` alone the note's finding lines': a refuted one never
  open), the note's finding lines and the PR, item and wave, and answers the merge gate; it is refused while the
  worktree holds a change HEAD lacks, and with `--pr` (a GitHub remote) unless the head is the PR's pushed head,
  and with `--pr` there it is also posted on the head as the commit status `brain/review` (its counts only), which a
  merge gate on another machine trusts from a login of `merge.review_signers` (default: the repo's owner); the
  error score counts each PR's confirmed findings by severity, lens and root cause, per wave, and says
  whether the reviews may lighten (the findings per PR fallen over two waves in a row). **`brain review rounds PR`**
  lists a PR's review rounds (one per head stamped with `--pr`, the same note on the next head a re-stamp of its
  round, its high findings from `--high` or the note) and
  says when they do not converge: the high findings not halved over the last three rounds, the next step a
  structural decision put to the owner rather than another round (it says, never refuses).
- **`brain review-owed [add ITEM --pr P --why W | settle ITEM --pr P --evidence E]`**: the PRs merged without their
  review round, marked on their item and shown by `brain next` until a review run after the merge is recorded
  ([`docs/review.md`](docs/review.md), « Merged without its review »).

### The session tree

A session has two ids: its transcript's (`CLAUDE_CODE_SESSION_ID`: the ledger, the session records, the budget watch,
the cockpit) and the desktop app's `local_` id (`CLAUDE_CODE_HOST_SESSION_ID`: `SendMessage` and the app's session
tools). The SessionStart hook records both, and the parent, task and short name the session's own app metadata file
holds (`spawnedFrom`, read through a closed list of keys: never the files' reports, reminders, prompts or MCP
configuration); the briefs' hash in the token ledger gives the parent of a session the app never knew. The Stop hook
adds `host_id`, `name`, `parent`, `children` and `role` to the session record, and writes the child's end-of-turn
report, `<BRAIN_HOME>/sessions/<id>.report.json`: its PRs and its branch's head, the items and DDRs it names, what it
waits on (a wrap-up marked blocked, a question), what comes next (the wrap-up's question, else the plan's next step)
and its recap.

Each item of a report has a role (`brain.sessionwork`), read at zero token: **delivered** (a merged pull request the
session opened: it closed the item with it, or its title ends with it, « … (wi-x) »), **acted** (a `brain item` write
that succeeded), **assigned** (its brief names it, or it claimed it) or only **mentioned**. In doubt an item is acted,
never delivered: an item left to do is not, nor one whose last write does not show what it left (`| tail -1`), nor one
closed with a `--pr` that the command line does not say. « Merged » is the desktop app's word, or in the cockpit's
detail the graph's. The items worked on come first and are never cut.

- **`brain sessions [--hours H] [--all] [--json]`**: the sessions active in the last 24 h with both ids, role
  (`master`, `sub`, `relay`, `solo`), parent, children live/started, state and context against its budget (the
  brief's; a master's without one: config.json `usage.master_budget`, else the model's window, 1M). The options may
  come before or after `tree` and `show` (only `--json` applies to `self`, before or after it).
- **`brain sessions tree [ID]`**: the families with a member active in the last `--hours` (the app's last activity,
  else its SessionStart), or ID's, each child with its report: a master learns what its children did without paging
  their transcripts (archived branches counted, `--all` draws them). A session detached to the top level
  (`lineageDetached`, a hand-over's session living on) heads its own family; a parent the app's file no longer names
  does not come back from the ledger or the brief hash (the briefs give a parent only to a session the app does not
  know). A report's wait and recap come from the wrap-up of its last turn only. The first five items worked on are
  printed with their role, then how many more, and how many are only mentioned.
- **`brain sessions show ID [--report]`**: one session by either id (a prefix of 8 or more) or its short name, its
  family with each child's items, every item it worked on by role, and what a message would meet: live and working (it
  waits in the queue), idle (it starts a turn), waiting (it wakes the session before its background task does), archived
  (lost). `--report` prints its last final message in full, read from its transcript, never stored.
- **`waiting`** (`brain.background`): the three commands above print it instead of `idle` for a session whose turn ended
  with a background task still running; `tree` and `show` add « waits for » and the task: a command, an agent, a
  workflow or a monitor, since when, and how long the same one took before in that session. Of a command only the
  programs, their subcommands and the script files the Brain knows are shown (`python -m pytest tests`, `run.sh`): any
  other word may be a secret. `--json` keeps `state` at `idle` and adds `background` (`task`, `kind`, `what`, `since`,
  `for_s`, and `usual_s`, `range_s`, `runs` when a time is known). A server left running reads as a wait too.
- **`brain sessions self [--json]`**: this session's own app id (`local_...`, from `$CLAUDE_CODE_HOST_SESSION_ID`,
  read as the stamps read it: only when the app's file of that id names this transcript), the one a report to its
  coordinator is signed with, never the coordinator's nor the shared notes folder's (`brain brief` says so). Exit 1
  outside an app session, on a malformed id, or on an id inherited from another session's shell (a `claude` started
  there; `--json` gives `"inherited": true`): the app's get_session tool with the id `self` tells it then.
  `--parent` prints instead the app id of the live session that started this one, the coordinator its reports go
  to: the app's file of this session, its SessionStart event, else the token ledger's brief hash with the transcripts
  written since this session started read again in memory (a Linux host the desktop app drives remotely has no app
  file). Never a dead or detached link: none for a session the app detached to the top level (a hand-over's
  successor), nor for one whose parent the app archived or whose SessionEnd the ledger holds. Where detaching is not
  seen, a hand-over's successor gets its predecessor while it lives (`brain brief` never names it: a hand-over's task
  names no item of its own). Exit 1,
  with the reason, when none is known (`--json`: `parent`, `source`, `child`, `task`, the item its task is about,
  and `why`).

`brain decision ask`, `answer`, `ack` and `archive` (and the question-tool capture) stamp the session's transcript id
and its app id with the machine (`host_id`, `machine`), the app id only when the app's own file of it names this
session's transcript (a `claude` started from a desktop session's shell inherits that session's id); `brain check`
(`brain.sessions`) refuses a DDR stamped on this machine in the last 7 days whose `local_` id matches no session the
app or the ledger knows, and warns for an older one (its session may have left the app and the ledger's two months
since), one stamped elsewhere or before the stamps.
The resume pack prints both ids, the app id under the same rule. The cockpit's sessions panel shows the short name (else the app id) in Session, then
Role, Parent, Kids (live/started) and Ctx (% of the budget), and the ids in a session's detail.

**The master's watch** (the budget watch, `budget.sh`, `brain.budget`): a session that started a session is a master
(a `start_session` call the owner asked for, or one that starts a proposal by its `proposal_id`, whose result is not
an error, or a child the app's files name; a proposal card, `offer` or `own_initiative`, starts nothing until the
owner starts it), its children read from the app's files
and the SessionStart events. A child is live until the app archives it (its recorded end counts only for a session
the app does not know: the app resumes its own on a message). At 70 % of its budget it says how many more children
fit before 80 % (the context a child costs, measured on the family, else 22k); at 80 %: start no new child, hand over
to a fresh master and drain yours (ask the owner nothing new, touch no other master's children), with a draft
hand-over note listing the live children with both ids, items and their state now (read from their transcripts); at
90 %: drain only, compact only once no child is alive. A master also gets its hand-over threshold as a step of its
own (wi-brain-coordinator-auto-handover): the run mode's `handover_at` once config.json sets one, else the owner's
60 % mandate (`brain.handoverdraft.threshold`, read once per master), unless it is a lot that started a session (another
session started it, and its name says no coordinator: its own budget's steps hold); said once, it points to `brain handover draft`
and to proposing the successor as a card (the app starts a session only in a turn the owner typed). Past that
threshold, the 70 % step no longer counts the room for more children: it says to start no new child, hand over and
drain. Each step gives
the cost of one wake after the prompt cache expired; a subagent's tool call never uses a step up, the main thread's next call gives it. The master's row in the
cockpit turns yellow, orange and red at each step; `brain alerts` (`brain.alerts`) raises a master past 80 % with live
children, both read from the session tree at each pass (an archived master, or all of its children archived, close the
alert at once; a session the app does not know, master or child, also ends with its recorded `SessionEnd`, while one
the app knows lives until archived, since the app resumes it on a message; the state of a transcript the app's master
has left, after a `/clear`, raises nothing, its current transcript's own state decides, assuming the app moves its
file's `cliSessionId` to the new transcript after a `/clear`, as `brain.sessions.host_for` assumes too: not yet checked
against a real `/clear` in the desktop app, and were the app to keep the old id, both would go wrong: the current
transcript's state, which then has no app id, would count no live child, so the master past 80 % now would raise no
alert of its own, while the earlier transcript's state, still matched to the app's master, would keep its stale alert
at the pct it had before the `/clear` until the master or all of its children are archived or that state is pruned
(14 days); a master the tree does not know counts while its watch state is under 6 h old). An unarchived master left
past 80 % with unarchived children keeps its alert until the master or all of its children are archived (or, for one
the app does not know, ended; archiving one child of several keeps it, with one live child fewer) or its watch state
is pruned (14 days), by design: those children still spend; the governor reminds a master past 80 % that calls
`start_session`, and lets the call through: nothing blocks a new session.

**A child stalled mid-lot** (`brain.childwatch`). A coordinator learns of a child from its reports, and
a child whose process died, hung (a full `/tmp`), or whose turn ended on a usage refusal sends none: lots have stalled
for a day and more with their commits unpushed, found only the next morning. `brain alerts` and `brain status`
(source `child`, key `child:<id>`, carried by the brain's own project, probed, never with `--quick`) and the
coordinator's own `brain resume` (its last section: « Stalled children », those of the archived coordinators it took over
from included) name each child that is not archived, has
been silent 3 hours or more and at most 7 days, waits on no one (no question pending, no wrap-up marked blocked: the
owner's queue shows those) and holds unfinished work: modified or untracked files in its folder (the app's worktree,
else the folder its transcript last ran in, else its SessionStart's), commits on no remote branch (`git rev-list HEAD
--not --remotes`), or a PR the app (or its last report) saw open. When it stopped mid-turn, on an API error or a usage
refusal (the client's `<synthetic>` message, which the cockpit reads as idle) or has no transcript here: error with
commits or files that are nowhere but in its folder, warn with its work pushed and a PR open. Info when its turn ended
cleanly (it waits on a message: a merge, an answer). `alerts: levels: {child: ...}` of the brain's own project sets one
level for all of them (declare it only once every machine and CI run the release that carries this source: an older
engine refuses an unknown source).
On a host whose app runs on another machine (a remote session's host), the app's archive flag is not on disk: a
child whose `SessionEnd` the ledger holds counts as archived, since the archive stops its process and a crash or a
hang leaves none (a later SessionStart reopens it). Zero token, no network, read only: it never writes the app's files
and never resumes a session; the line says to message the child or take its work over.

**A green PR no one merges** (`brain.greenprs`, source `green-pr`, one alert, key `green-prs`). The open PRs of the
registry's repos that are green, reviewed and without conflict: warn once one has waited an hour, each with its wait and
whose word it needs; info when none is known to wait and a repo could not be read. `brain alerts` asks gh (a repo that was
read not again for half an hour); with `--quick`, and in the views, the last readings stand; a project's `levels:
{green-pr: ...}` sets another level.

### The coordinators' hand-over

A coordinator hands over to the coordinator it starts (or to the run of a scheduled task it fires, below): a
hand-over note, then Remote Control on for the successor and off on itself, two calls the guard lets through only when
its conditions hold ([`docs/guards.md`](docs/guards.md), Remote Control's three exceptions). `brain handover` (`brain.succession`, machine-wide) scripts the note and checks
those conditions before the calls, at zero token, from the files the guard reads:

- **`brain handover write [--from FILE|-] [--successor NAME] [--successor-task ID] [--id ID]`**: the note,
  `<BRAIN_HOME>/handover/coordinator-<date>-<name>.md`, whose first line is `From <app id> (<name>), <date> UTC` (the
  guard reads the first app id of its opening as whose note it is), then the successor's name and the body. With
  `--successor`, the successor's brief beside it, `<note>.brief.txt` (never read as a note): its first line carries
  the word `ultracode`, so ultracode is on at every hand-over (the keyword in a session's first message turns it on
  there), then the note to read and the predecessor to archive first. With `--successor-task`, the note is offered to
  that scheduled task's run (« A successor started by a scheduled task », below).
- **`brain handover draft [--id ID] [--chain FILE] [--updates N] [--json]`** (`brain.handoverdraft`,
  wi-brain-coordinator-auto-handover): the note's body drafted, never a blank, to complete and pass to `brain handover
  write --from FILE`: the run mode and the hand-over threshold, the context now (the budget watch's state); the chain
  log (of the notes the session and its ancestors wrote, the last written holding `- UPDATE` lines; `--chain` names
  another) and its last N UPDATE lines (default 8), quoted (`> - UPDATE`) so that the note is never taken for the log, the
  predecessor's own note (a coordinator the app detached at its hand-over still has one); the live children (where the
  app runs on another machine, an ended one too: it may be resumed) with both ids, their
  state, items, PRs, branch and what each still waits on (their reports), the stalled ones (`brain.childwatch`), the PRs the
  reports name and what waits on the owner; then `TODO(coordinator)` sections (the mandate carried over, what else
  waits on the owner, what is left). It reads the session tree (the app's files, else the ledger's SessionStart events
  and the briefs), so it drafts on a host whose app runs on another machine too. The successor is then proposed as a
  card (`start_session`, initiation `own_initiative`, the brief `write --successor` leaves as its prompt): an
  unattended start is the app's limit; the other way is the owner's scheduled task (« A successor started by a
  scheduled task », below). Exit 2 when the session is in no file.
- **`brain handover wait --successor ID [--id ID] [--timeout S] [--json]`**: before Remote Control on for the
  successor, a bounded wait (default 120 s, at most 600) for its first turn, polling the app's files: exit 0 once it
  is live, 1 when the bound passed with it still starting (the guard of 0.4.0 lets `on` through while it starts; on a
  refusal that says it is unknown, wait again and retry once) or when it is no successor of this session (archived,
  another's, not a coordinator), 2 when the app's files cannot be read.
- **`brain handover check [--id ID] [--successor ID] [--json]`**: each condition (a coordinator by name or a chain
  root, started by one, its note under 6 hours old, its successors live and detached), whether `on` and `off` would
  pass, its children and the predecessor, which an incoming coordinator archives first (a session's own archive is
  refused); exit 1 when the hand-over would be refused, 2 when the app's files cannot be read. The `children` line
  lists each session it started as archived, detached or blocking (any other: the app archives a parent's side
  sessions with it and refuses while one works), with what a blocking one needs (detach a live one; archive a
  finished one once its work is merged, else detach it); only the session that started a child may detach it, so
  the outgoing coordinator detaches them before its archive. The `predecessor` line says to archive it only once none
  of its children blocks, and lists those that do (wi-brain-handover-detach-children). A blocking child changes no
  exit code; `--json` gives `children`, `blocking`, `parent_children`, `parent_blocking` and `parent_archived`.
  Where the app's files are on another machine (a remote session's host), the guard's conditions cannot be
  read, so it still exits 2, but it lists the session's children and its predecessor's from the ledger and the
  briefs: only the app's archive flag counts as archived, so every child blocks there, one whose SessionEnd the ledger
  holds included (the app resumes an ended session on a message: whether it is archived is read where the app runs;
  its advice says so), with brain.childwatch's line when it stalled; `--json` gives `remote: true`, `ok: false` and the same
  children keys.
- **`brain handover root [ID] [--reason TEXT] [--clear]`**: the owner's, in their own terminal (refused in a Claude
  Code session's shell, and by the guard to every session, like `brain usage allow`): a session the owner started
  (no parent in the app's files) marked a chain root, `<BRAIN_HOME>/handover/roots.json`. A root hands over without a
  coordinator's name, and the coordinators it starts pass the parent condition through it, until `--clear`; a
  marked id that a session started, or that the app's files do not know, is no root. No ID lists the marks. The mark
  is automatic since wi-brain-handover-auto-root (HANDOVER-1): the first prompt of a session the owner started, when
  it asks for a coordinator (`brain.succession.ROOT_WORDS`: coordinator, coordinateur, coordination...), marks it
  through the UserPromptSubmit hook (`midsession`), its reason naming the hook, and the owner is told; it judges the
  session's own transcript and the app's count of completed turns, so a later prompt, a session another session
  started, or a prompt that names none marks nothing, and the guard refuses a session that runs the hook's entry by
  hand. `brain handover root` stays the fallback, `--clear` the undo.

#### A successor started by a scheduled task

The desktop app starts a session only in a turn its owner typed, so a coordinator at its threshold can only propose
its successor as a card, and the chain stops while the owner is away. A scheduled task with a **Manual** schedule is
another way in (wi-brain-unattended-successor-start): the owner creates it once, the coordinator fires it
(`run_scheduled_task`, the same as Run now), and its run is a session of the app the owner can open and steer. The
engine creates no task and fires none; `brain.handoverclaim` is the hand-off between the two sessions, since the run
gets a fixed prompt and is told nothing else:

1. The owner creates the task in the app (Manual, the brain's checkout as its folder, the worktree on), with the
   prompt `brain handover task-prompt` prints. The prompt never changes with the engine: what may change is in the
   claim's output. The guard refuses the creation or a change of a task to a session.
2. At its threshold the coordinator runs **`brain handover write --from FILE --successor NAME --successor-task ID`**,
   which records the note as offered to that task (its id: `list_scheduled_tasks`), then fires the task once.
3. The run's first command is **`brain handover claim [--note FILE] [--id ID] [--json]`**: it gives the newest note
   offered in the last 6 hours to this session, and to no other one:

   | Exit | What happened |
   |---|---|
   | 0 | the note is this session's: its path and the next steps (the same note when the session asks again) |
   | 3 | no note waits: never offered, offered too long ago, already taken, or the session's own (each is named); the run stops there, at next to no cost |
   | 1 | the note `--note` names is another session's |
   | 2 | the record cannot be read or is a newer brain's, another claim holds the lock for 30 s, or `--note` names no hand-over note |

4. The coordinator reads `brain handover claim --list` (each note offered or taken, by whom) until a session took its
   note. A run the app refuses, or one that never claims, falls back to the card: the successor's brief then starts
   with `brain handover claim --note <the note>`, so a run fired later finds nothing.

One successor per coordinator: once its note is taken, `write --successor-task` is refused, the next day's note too. A
note written again without a task withdraws the offer; when it was taken already, or the record cannot be read, the note
is still written (its successor may need the addition), the command says so and exits 2. The record is
`<BRAIN_HOME>/handover/successions.json` ([`docs/formats.md`](docs/formats.md)), changed under a lease lock that a
holder's death releases. A damaged record stops every claim, the card's too: once `handover/` shows no note offered and
not taken, the owner moves the file aside, and the next offer starts a fresh one.

**Not checked yet**, and so not assumed: whether the app lets a session fire a task outside a turn the owner typed and
in auto mode; whether it runs a task that was *changed* to Manual (`run_scheduled_task` refuses a task the app lists as
not enabled; `list_scheduled_tasks` shows it without running anything); whether the run may start sessions of its own
(where it may not, it proposes cards). The app records no parent for the run, so the guard does not read it as the
predecessor's successor: the predecessor's archive and Remote Control stay the owner's. The prompt asks for a
coordinator, so the UserPromptSubmit hook may mark the run a chain root, as any first prompt that does in a session no
other one started: it may then hand over in its turn.

### A lot's leftovers

What a lot leaves to whoever continues is named by a node of the graph before its session is archived, never left
only in its shared note (`brain.leftovers`, wi-brain-lot-leftovers-harvest, format `leftovers/v1`): the close-item
procedure ends the note with a `## Left` section, one line per point, its id first (`- wi-x: ...`, `- wi-y
props.external_blocker: ...`, `- les-z: ...`), `now` for what the coordinator handles before the archive (ticked `[x]`
then), or the single line `none`; the report's first line lists those ids, inside the 400 characters a coordinator is
relayed. `brain leftovers` (machine-wide, zero token) checks it:

- **`brain leftovers check [PATH...] [--session ID] [--archive] [--draft] [--json]`**: every point of a note's Left,
  Not done, Follow-up and For whoever continues sections (any format, any heading level) names a node that exists in
  the registered projects' stores (a prop it claims, `<id> props.<key>`, set on it), is `now` or `none`; the others
  are listed with why (no node named, an unknown `wi-`/`ddr-`/`les-` id, a prop not set). `PATH` is a note or a
  folder of notes; `--session` reads the notes an app session wrote (its transcript's `Write` calls in a shared notes
  folder); `--archive` counts a `now` point not ticked, as the guard does; `--draft` prints a `brain item add` to
  review per unresolved point, never run. Exit 1 on a point left to no item, 2 when nothing can be read.
- **`brain leftovers line NOTE`**: the report's first line, `Left: wi-a, wi-b props.external_blocker, now (1)` or
  `Left: none`.
- **`brain leftovers sweep [--coordinator ID] [--draft] [--json]`**: the check over a coordinator's shared notes folder
  (default this session's), `now` points counted: what to file before archiving its lots.
- **`brain leftovers file NOTE... [--write] [--take ID[=ANOTHER-ID]] [--skip ID] [--pr REF]`**: each point left to no node
  becomes one proposed item, by `brain item add`, in the checkout it runs in; without `--write`, the plan. A point with no
  id at its start and no priority waits for `--take`, by the id the plan prints, as does one that an open or closed item,
  an unmerged branch or another point says already ([`docs/leftovers.md`](docs/leftovers.md)).

With config.json `guards.archive_leftovers` at `refuse` (or `ask`), the guard refuses an `archive_session` (or asks
the owner's card) while a note its target wrote leaves a point to no item ([`docs/guards.md`](docs/guards.md), « The
leftovers gate »).

### The night queue

The lots a coordinator prepares in the evening run one by one overnight, unattended, at zero token on the engine's
side (`brain.nightqueue`, wi-brain-night-queue-v1, machine-wide; runbook [`docs/night.md`](docs/night.md)). Each lot
is a headless Claude Code session, `claude -p` in the lot's worktree: the desktop app starts a session only in a turn
its owner typed, so the night goes through the CLI, on the machine's own Claude Code login (`claude auth status`; the
night never types, reads or stores a key, and refuses to start without a login).

- **`brain night add ID --cwd DIR --brief FILE [--kind lot|coordinator] [--budget N] [--model M] [--effort E]`**,
  `brain night list [--json]`, `brain night remove ID`: the queue, `<BRAIN_HOME>/night/queue.json` (`v` 1), in its
  order.
- **`brain night plan [--json]`**: what a run would do now, nothing started: the CLI found and logged in, the weekly
  quota against `night.quota_stop` (85), merges on or off (`night.merge`, off by default), each lot ready or not and
  its command. Exit 1 when the run is blocked.
- **`brain night run --apply`**: the owner's gesture or their scheduled task's (the guard refuses it to a session,
  category `arming`, and it refuses itself while any session marker is set; without `--apply`, the plan; SIGTERM,
  SIGHUP and Ctrl+C stop the running session's tree and write the digest before the lock goes). Each ready lot in
  order: the quota checked first (the week's reading plus the night's own spend since it, converted by the ledger's
  calibrated $ per %; at the stop, or unknown: no reading, one older than 12 hours, or one older than 60 minutes
  without a conversion, the night stops), the session told to read its brief and
  to write its result file (`done`, `continue` or `failed`, its PRs, whether one touches a one-way door); `continue`
  gets another turn while its context stays under `night.restart_at` (0.6) of its budget (an unknown context counts
  as past it); past it a coordinator writes its hand-over note and a fresh successor carries on
  (`night.max_restarts`), a lot stops checkpointed. Only a PR the lot made (the branch its worktree was on when the
  lot started, and a commit of that branch) is gated; one the lot merged itself is flagged, and a one-way door there stops the
  night, as does a merge from the lot's branch, asked of GitHub, that its result does not name. Each PR is held for the
  morning (merges off, a repo not in `night.repos`, a checkpointed lot, a draft, a one-way door: a contract lock, a
  schema, a licence, a version, tag or pin PR, a `Contract:` line, `night.hold`; not the machine declared the merger) or merged
  alone: `brain merge-ready` for that PR, then `gh pr merge --match-head-commit` (never `brain ship --run`, which takes
  the whole queue). A PR merged already is checked first, by its head commit in the lot's worktree. The first failure (a session's error, a timeout that stops its process tree, no result, a merge the
  merger did not do) stops the night; so do, as no failure of the lot, the account's usage limit (`quota`) and a login
  that ended (`blocked`, until the owner logs in), the lot left in the queue unless it had said it was done. A lot that
  ran leaves the queue at once, and the digest is written after each lot and on a crash. An edit of the queue, by a
  session's `brain night add` or by the run, holds the lock `night-queue`, so neither loses the other's.
- **A night's session merges nothing and answers nothing**, two ways. Claude Code is told to deny it `gh pr merge`, `gh
  api` on a merge or on the main branch, a `git push` to the main branch and the plain spellings of the engine's own
  merges: these rules read a command's text, and a variable, an alias, a script or `curl` gets past them, so for `git`,
  `gh` and any other program they are a reminder, not a lock (a protected main branch is one). And the session carries
  `BRAIN_AGENT_SESSION=night`, under which the engine refuses by itself, however it is called (`brain.nightmark`): `brain
  ship PR`, `brain ship --run` with its trains, `brain views --pr` (but `--no-merge`), `brain decision answer` (an ID,
  `--batch`, `--captured`; a `--dry-run` passes the marker, but shows only an answer that the session's own question tool
  captured), `brain queue done`, an answer in `brain record ddr` and its `--import`, the owner's actions (`brain queue
  apply`, `brain release tag`), and `brain night run --apply`. While the night runs, a session that cleared the variable is
  still known on Linux and Windows, by the run above it (the process that holds the night's lock, else its command line); a
  program that left its parents and its environment both, or on macOS the environment alone, is not. A stack
  the lot brings up is started without the variable; a terminal that kept it is told to open a new one.
- **What a turn leaves running** is stopped: at the turn's bound, on an interrupt, and 630 seconds after it ended by
  itself; the digest names it. On Linux each program that carries the turn's mark goes, with all below it and below the
  session, one that cleared its environment included while the program that started it runs. A stack brought up by
  `brain up` stays. One below the session whose environment cannot be read may be either: it is not stopped, and the
  digest names it (« left running, not stopped »).
- **`brain night digest [--date YYYY-MM-DD] [--json]`**: the morning digest, `<BRAIN_HOME>/night/digest-<run id>.json`
  (`v` 1, the run id its start in UTC) and its Markdown, its lines through the secret patterns: merged, merged by a
  lot itself, waiting on the owner (held PRs, a failed or stopped lot's PRs never gated, checkpointed or stopped
  lots), failed, each lot's turns, restarts and cost.

v1 is bounded: one machine, one lot at a time; the scheduled task that starts it, and the machine kept awake, are the
owner's to plan and apply (wi-brain-night-test-phase).

### Run modes

The owner's standing authorizations of each way the Brain runs are settings, config.json `run_modes` (owner-only:
`brain config set` refuses it), read by the engine instead of rule prose (`brain.runmodes`,
wi-brain-run-modes-settings). Three modes: `auto` (the day's coordinators and their lots), `night` (the night queue)
and `objective` (a loop toward an objective); `run_modes.current` names the one in force (default `auto`). Each mode
may hold its coordinators' session cap (`sessions`: read by the coordinators, not enforced; the usage guard's hook
enforces `usage.guard.sessions`, and `brain check` refuses a mode cap above it), its quota stop (`quota_stop`, default
85 %), its hand-over threshold (`handover_at`, default 0.8 of the context budget; `night` falls back to
`night.quota_stop` and `night.restart_at`, then 85 and 0.6) and its merges made without a per-PR word (`merge`: per `OWNER/NAME`, the conditions that must
all hold, the globs that leave a PR to the owner, the ADR that grants it; a repo not named waits on the owner; the
`night` mode's merges are the night queue's `night.merge` and `night.repos`, shown with that source, and `brain check`
refuses a `run_modes.night.merge` nothing would read). The
values copy what the owner's ADRs grant; no key grants anything by itself.

- **`brain modes show [MODE] [--json]`**: each mode resolved, the one in force marked, each value with where it comes
  from (the key, or `default`); a merge condition this engine does not know is shown as such, never an error.
- `brain usage quota`'s advice reads the quota stop of the mode in force: from the stop at the reset, only P0/P1
  waves; once the week's percent now reaches a stop the mode sets (not the default), « open no new wave »; the
  5-hour window keeps the default line and no stop. `brain brief`'s checkpoint line says the mode's hand-over
  threshold. The night queue takes `run_modes.night`'s `quota_stop` and `handover_at` over `night.quota_stop` and
  `night.restart_at` when they are set.

## Lessons

What each finished item teaches is a node of the graph, so it can be found, counted and fixed, at zero token
([`docs/lessons.md`](docs/lessons.md)):

- **`brain retro ITEM`**, a step of the close-item procedure: the friction signals of the sessions that served the
  item (merges and conflicts, guard refusals, failed tests, waits, tokens against the estimate, the owner's minutes,
  pushes to its PRs after they were opened), the known lessons of the signals that fired and five questions; the
  session answers in a few lines (`--record --note ...` writes them on the item). `brain retro --wave W`: a wave's
  deep retro.
- **`brain lesson add|seen|settle`**: a Lesson node (`nodes/lessons.yaml`) with its trigger, anti-pattern and check, learned
  from an item or a PR; a lesson close to a known one is refused, to be marked `seen` instead. A lesson seen twice
  (once if severe) with nothing fixing it, or recurring after its fix, files an item proposal, its fix a script
  first, a rule last. `seen --caught` records a catch (a guard's refusal, a failing check stopped it first): counted
  apart, never a regression nor a proposal. `settle` gives the status of one whose cause is dealt with (enforced,
  resolved, archived), refused without what shows it.
- **`brain lessons --follow`**: each lesson and what it led to (the item, its PR, whether it recurred since), and the
  friction per item by week. **`brain lesson rules`**: the iron rules (`Σ-NAME`) cited in each registered repo's
  Markdown, read only. **`brain lint lessons`**: the lessons a script could check (guard candidates) and those that
  should say why not.

## Technologies

The technical choices a project's bricks rest on are nodes of its graph once its store takes the `tech` layer
(`research_graph --store notes/graph layers add tech --write`), at zero token ([`docs/tech.md`](docs/tech.md)):

- **`brain tech add tech-ID`**: a Technology node with its ring (adopt, trial, assess, hold, superseded), its
  kind, licence, vendor, locality, switching cost, modules and aliases, and its edges: the ADR that chose it, what
  uses it, what it needs, the choice it is an alternative to (why not now, what would reopen it). Every target is
  checked before anything is written. **`brain tech limit TECH`**: a ceiling, an Assumption the premises' evaluator
  reads (watchable, or checkable with a `v1:` check).
- **`brain tech why|alternatives|deps|dependents TECH`**: why it was chosen (its ADRs, limits, users), its
  alternatives (why not now, the trigger, the bench, what blocks them), what it needs and what needs it.
- **`brain tech rings [--module M] [--expertise E]`** (bare `brain tech` too): the technologies by ring. `brain sync`
  writes the view `tech_rings.md` beside the store's board, and `brain check` names it when stale.
- **`brain tech measure [TECH|LIMIT] [--write]`**: each limit's value read from its `measured_by` (a probe, the
  token ledger, a bench node's number), recorded with its day (`props.value`, `props.measured`), never typed.
  **`brain tech triggers [TECH] [--write]`**: each alternative's trigger written as a `v1:` check, read by the
  premises' evaluator (met when it holds); a met one becomes a revisit question in the decision queue (brain sync
  files it, the alerts pass shows it), never a switch; a trigger without a metric is a dated review line in the
  weekly digest.

## Concepts

The ideas a project embodies are nodes of its graph once its store takes the `concept` layer (`research_graph --store
notes/graph layers add concept --write`; [`docs/concepts.md`](docs/concepts.md)): a **Concept** (an idea, its
definition required) and the **Mechanisms** that realise it (artificial, biological, mathematical or physical), with
the analogies between mechanisms. They are written by `brain item add --type Concept|Mechanism` and `brain item link`.
An `analogous_to` edge carries its `strength` (`formal`, `functional` or `metaphor`), a formal one its `mapping`:
`brain item link` refuses to write one without them, and `brain check` refuses a store that holds one (the store
schema's `edge_props:`).

## The rules across their sources

The same rule is often written in several places, and the copies drift apart. **`brain rules diff`** compares them,
at zero token (`brain.rulesdiff`). It changes no file: it writes only, like every brain command, the engine's timing
event of the run (`brain.selftime`), and a restricted note's error line in `ledger/errors.log` (below).

- **The sources.** This machine's `~/.claude/CLAUDE.md`; the brain's global rules (`config.json` `rules`, else the core
  plugin's copy that `brain lint rules` reads); the project's `CLAUDE.md` files (`--project`, else the repo of the
  current folder); and the machine's feedback memory notes (the notes under Claude Code's
  `projects/<key>/memory/` whose front matter says `type: feedback`, or `metadata: {type: feedback}`). Each one can
  be named by a flag instead: `--machine-rules FILE`, `--global FILE`, `--project-rules FILE`, `--notes DIR`. A file
  or folder named by a flag that cannot be read exits 2; a default place that holds nothing is listed as skipped.
- **The units.** A rule as `brain lint rules` cuts it: a bullet with its wrapped lines and sub-bullets, a numbered
  list with its lead, a paragraph (headings and a YAML front matter left out). One feedback note is one unit.
- **The classes.** *Identical*: the same words in another file, however short. *Near*: close by content words, with `brain lint
  rules`' measure (a Jaccard index of 0.5, or a containment of 0.75). *One side*: in one file only. *Contradictory*:
  two units give different values to the same subject in the same scope. *To check*: a unit touches a subject, but
  no single value of it could be read.

The text report lists each class with its count, each unit by source, file, line and a short excerpt; `--json`
gives each unit's source, file, line, class, subject, value and scope. Differences are not failures: the command
exits 0.

**The subject list** is what makes contradictions computable, without a model. It is the owner's, kept in their own
brain, never in this engine: `config.json` `rules_diff.subjects` names it, relative to the brain's root, or
`--subjects FILE`. Without one, the report says that no contradiction was computed. Each subject has an id, a kind
(`guardrail` or `preference`), an optional topic and a closed set of values; each value has its patterns, in French
and in English, and may have `not` patterns: a negation that cancels it in a sentence they match. A pattern is a
regular expression, or a list of them that must all match, searched in each sentence of a unit (case and accents
ignored; a sentence does not end after « e.g. », « i.e. » and the like). A sentence that matches exactly one value of
a subject is a claim: (subject, value, scope). Its scope is one of the list's `scopes` that the sentence names, else
the one an earlier sentence of the unit named, else its heading's, else `any`. An invented example
(`tests/fixtures/rules-diff/subjects.yaml` has the whole file):

```yaml
v: 1
scopes:
  this-repo: {en: ['\bin this (?:repo|repository)\b'], fr: ['\bdans ce (?:repo|depot)\b']}
subjects:
  - id: git-authority
    kind: guardrail
    topic: {en: ['\bwho (?:commits|merges)\b'], fr: ['\bqui (?:commite|merge)\b']}
    values:
      ask: {en: [['\bnever\b', '\bcommit']], fr: [['\bjamais\b', '\bcommit']]}
      automerge:
        en: [['\bmerge\b', '\byourself\b']]
        fr: [['\bmerge', '\btoi-meme\b']]
        not: ['\b(?:never|not|jamais|ne)\b']
```

With it, « Never commit without being asked » and « Crée et merge tes PR toi-même » are one subject with two
values: a contradiction, though one is English and the other French. « Never merge your PRs yourself » is no claim
of `automerge`.

**Restricted notes.** A project whose notes must never be copied is listed in `config.json` `rules_diff.restricted`
(memory folder keys, or project folders, turned into their key the way Claude Code names the folder); each
`--restricted-notes DIR` is added to them. A memory folder whose key is a restricted key, or starts with one and a
`-` (the project's worktrees), is never read as ordinary notes, even when `--notes` names it (the report lists it as
skipped); an entry that matches no folder of the machine is reported. One function reads these folders: for each
feedback note, its file name and the ids of the subjects it touches, nothing of its text. It catches every exception
and logs only the exception's class and the note's name to `ledger/errors.log`, and it refuses to run in an agent
session (`CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT` or `BRAIN_AGENT_SESSION` set): the report then says the notes were
not read, and they stay out of the ordinary notes.

### Texts restated: the overlap check

`brain check`, in a brain's own root, warns when one of the brain's own texts restates another: a rule, a procedure
step or a memory note whose 8-word runs, once ids, dates, numbers and the brain's entity names are dropped, are at
least `overlap.warn` (20 %) of the smaller one's (`brain.overlap`, docs/overlap.md, after agency-agents' originality
check). It is a warning, never an error; the roots, the exclusions and the levels are `config.json` `overlap` keys,
and the review's procedure lens is given the pairs a PR's files take part in.

## The compiled content: the rules off the hot path

By default the session start injects `config.json`'s `rules` as the brain's checkout has them: its working copy,
whatever its branch and its edits. Under **`config.json` `compiled.on`** (off by default; `brain.compiled`,
wi-brain-compiled-content) it injects what a job compiled before:

- **The job** runs detached at each session end (`compile.sh`), or now with **`brain rules compile`** (`--no-fetch`;
  `--clear` removes what it wrote). It fetches the brain's `origin/main` (`compiled.ref`: another remote branch, or a
  frozen commit, a sha or a `vX.Y.Z` tag, never fetched), copies `config.json`, its `rules` and its subject list as
  committed at that commit into `<BRAIN_HOME>/content/current` (with a `sha` file), and writes
  `<BRAIN_HOME>/compiled` (the layout is in [docs/formats.md](docs/formats.md#the-machines-files)). A fetch that fails
  is no failure: the last commit fetched is used, and the injected text says so in its first line. Only approved text
  is injected as an instruction: main's snapshot, or this machine's own files; what the job adds (the offline line,
  the held-out line, the machine's facts) follows a fixed template with its names filtered.
- **One hook per level**, each within its cap, so Claude Code's cut at 10,000 characters per hook never reaches
  another level: `inject-rules.sh` the global rules, `inject-level.sh machine` this machine's own rules file
  (`<BRAIN_HOME>/machine/rules.md`) and its facts, dated (`brain doctor`'s `facts.json`), `inject-level.sh project` the
  project-on-machine file (`<BRAIN_HOME>/machine/projects/<project>.md`, the project found from the event's folder).
  The hooks read those files in bash builtins: no network, no probe, no Python; a content older than 7 days is said
  in one line.
- **The budget**: `compiled.caps` (global 9,000, machine 2,000, project 2,000 characters; 10,000 at most) and
  `compiled.total` (12,000 per session). Over it, the preferences are held out, the global level's from its end
  first, into the folder's `index.md`, which the injected text names; a locked line (`<!-- lock -->`) or a guardrail
  (a rule that touches a `guardrail` subject of the subject list, `brain rules diff`'s) is never cut. With no subject
  list nothing is a preference. A subagent gets the locks, the guardrails and the machine's facts only
  (`compiled.subagents` `all`: the session's global text).
- **`brain rules explain`** (`--project`, `--json`) says what the session start injects here and why: the ref and
  sha, the fetch, each level's size against its cap with its locks, guardrails and preferences, the total, what a
  subagent gets and what was held out; `--check` exits 1 when a lock or a guardrail is over the budget.
- **The heartbeat**: the job writes `<BRAIN_HOME>/heartbeat.json`, in counts only (the engine and `engine.min`, the
  rules' sha and fetch, the last memory sync's counts). **`brain status --machines`** lists it with those of the
  brain repo's `origin/machines/<name>` branches (`machines/<name>/heartbeat.json`, published there by `brain adopt`
  when it comes), with one alert for a machine silent for more than 7 days. Beside it stands each machine's engine
  version, the one wanted and the date of its last news, which each machine publishes on its own once `config.json`
  declares `coordination.stream` ([docs/messages.md](docs/messages.md), « Each machine's version »).

Turned off, the session start reads the rules as before at once: `inject-rules.sh` checks `compiled.on` itself, and
the level hooks and the job are registered only while it is on.

## Schedules and the alerts pass

A project's `schedules:` entry in the registry declares the brain commands a machine's scheduler runs, `{name:
{command, every, at, days, at_logon, machines, timeout, enabled, visible, floor}}`, with `days` the days `at` runs on
(`days: [mon]` is weekly, none is every day), `visible: true` for a console window (hidden by default) and `floor` for
a collector, whose data cannot be recovered: the slowest cadence its `every` may take (an engine before 0.5.1
refuses these two keys: declare them once every machine runs 0.5.1); the alerts pass, say (what it reads and leaves,
for a tool that would take its place: [docs/alerts.md](docs/alerts.md)):

```yaml
brain:
  schedules:
    alerts-pass: {command: alerts --all --notify, every: 15m, at_logon: true}
```

`brain schedule install` prints the plan for this machine and `--apply` installs it (`brain.schedule`): on Windows a
Task Scheduler task `\Brain\<name>`, as the user, in their session, through the venv's `pythonw.exe` (no console
window, for it or for the programs it starts: `brain.nowindow`), never two runs at once; on Linux a systemd user timer
`brain-<name>.timer` (else the user's crontab), through `bash -lc` so that the login profile's variables reach the
command. What this machine installed
(`<BRAIN_HOME>/schedules/installed.json`) and no longer declares is removed; a task registered by hand is never
touched. The installer's schedule step runs it, so a schedule is a plan line that `-Apply` applies; creating a
scheduled task stays the owner's decision: from a Claude Code session `--apply` is refused after the plan, and the
guards refuse it as `owner:scheduled`. A command holds the brain command's arguments only: a newline or an
unbalanced quote is refused by `brain check --all`. `brain schedule list` shows every declared schedule and the alerts pass's
**dead-man**: once installed here, the pass is SILENT when its last run (`_pass` in `<BRAIN_HOME>/alerts/state.json`)
or its install, the later, is older than two cadences of the machine's awake time (a machine asleep or off misses
no pass); the SessionStart health hook says so in one line and `brain status`'s alerts row shows
it. Without its channel's variable (`BRAIN_NTFY_TOPIC`) a pass sends nothing and says so in one line; the alerts go
at the first pass that finds it. Off Windows, the alerts' Task Scheduler folders are skipped. One pass runs at a time
per machine (`<BRAIN_HOME>/locks/alerts-pass.lock`, `brain.shutdown`): a pass that starts while another runs (a
logon pass beside the 15-minute one) is skipped, exit 0.

**One view of every scheduled task** (`brain.schedview`, wi-brain-schedule-settings): `brain schedule list` shows the
declared schedules and the tasks found under each project's `alerts: scheduler:` folders (registered by the project's
own setup), each with its cadence, its window (hidden or visible), enabled or not, its project's quiet hours (they hold
notifications below critical, never a run), a collector's floor, its last run, the file its value lives in and how it
changes; the cockpit's Settings tab has the same rows on its Schedules page (the declared ones: the page reads no
scheduler). `brain schedule set NAME [--every D|none] [--at HH:MM|none] [--days mon,fri|none] [--visible|--hidden]
[--enable|--disable]` prints the change of a declared schedule as its line before and after, in the file that declares
it (the registry, or the project's schedules file), and `--apply` writes it, the comments and the other lines kept; the
result must read back as the same file with that one entry changed and pass the checks. A collector's floor refuses a
slower `every` and a `--disable`; a block entry is shown as the change to make by hand; a found task changes where its
project registers it. Writing the file installs nothing: `brain schedule install --apply`, the owner's, applies it.

A project whose own installer registers tasks names where they change in its registry entry:

```yaml
demo:
  alerts:
    scheduler: ['\Demo\']
  schedules_owner:
    file: setup/settings.psd1          # the settings file its installer reads, relative to the project's root
    apply: pwsh -File setup.ps1 -Apply # the command that applies it (optional)
    floors: {collect-prices: 15m}      # a collector's slowest cadence, 1m to 1d
```

Each of its found tasks then says `change: <root>/<file>, then <apply>` (`(no apply command declared)` without one);
a task named in `floors` shows its floor and `BELOW FLOOR` when its cadence is slower, it has none (an event starts
it) or it is disabled, and a floored task the scheduler does not show is said under the list (`floors_missing` in
`--json`; never when the scheduler was not read, off Windows or on an error). A folder two projects name lists its
tasks under the first; a task the other one floors takes its owner and floor. `brain check --all` checks the key's
shape, each floor (a name once whatever its case, not a declared schedule's, which has its own `floor:`) and that
floors come with the project's `alerts: scheduler:` folders. The engine never writes that file: the value changes
there, by the project's own command.

### Dependency probes: loud fallbacks

A capability that relies on something outside the brain (a CLI's login, a tool's last output, an index's freshness,
a channel's last delivery, a collector's last data, the last backup) should not fail silently. Each such dependency
declares a token-free probe in the personal brain's `config.json`, under `probes`, with the machines it runs on; the
engine holds the probe kinds, never a probe per dependency (`brain.depprobes`):

```json
"probes": {
  "cli-login": {"kind": "command", "argv": ["tool", "auth", "status"], "expect": "logged in", "timeout": "20s",
                "level": "error", "about": "the session archive's summaries", "machines": ["host-a"]},
  "notify-delivery": {"kind": "json-age", "path": "$BRAIN_HOME/notify/*.jsonl", "field": "at",
                      "where": {"outcome": "sent"}, "max_age": "7d"},
  "backup": {"kind": "file-age", "path": "D:/backups/*.zip", "max_age": "26h"},
  "index-ui": {"kind": "http", "url": "http://127.0.0.1:4747/", "timeout": "5s"}
}
```

- `file-age`: the newest file matching `path` (a glob) was modified within `max_age`.
- `json-age`: a timestamp `field` (dotted) of a JSON file, or of the last line of a JSON Lines file that matches
  `where`, is within `max_age` (an ISO time, or seconds since the epoch).
- `command`: `argv` exits with one of `ok_exit` (default 0) within `timeout`, its output matching `expect`. Never
  through a shell, and a shell or an interpreter as the program is refused. The output is read for `expect` only: it is
  never shown, stored or sent. Declare read-only status commands only: the alerts pass runs them unattended.
- `http`: a GET of `url` answers one of `ok_status` (default 2xx or 3xx) within `timeout`. No header is sent, a URL
  with a user or a password is refused, and the URL is never shown.

Each probe may also give `about` (what relies on it), `level` (its alert's, default warn), `timeout` (default 10s, at
most 120s) and `machines` (none: every machine). Durations read `90s`, `15m`, `26h`, `7d`; paths expand `~`, the
environment's variables and `$BRAIN_HOME`. `brain config --check` (and `brain check --all`) checks every declaration.

The probes run in parallel, each with its own timeout, and are OK, STALE, FAIL or TIMEOUT. A command that runs past
its timeout is killed with every process it started (a `.cmd` shim's program too), and a probe still running then
never holds the command at its exit. The alerts pass runs them (`brain alerts` without `--quick`, when the brain's own
project is in scope) and raises `probe:<name>` at the probe's level on the brain's own project for each one that is
not OK, so the pass's notify path sends it once, again if its level rises, and `resolved` once it is OK again; one
that goes from a state not OK to another (STALE to FAIL) keeps its alert, whose message follows, and sends nothing
new. Each run is recorded in `<BRAIN_HOME>/probes/state.json`: the
state, why, when it ran, the last OK and since when. `brain status` shows a probes row once one runs on this machine
(`--quick`: the last run), and the cockpit's health panel a line. `brain probes` runs them now (exit 1 when one is not
OK, 2 for a bad declaration); `--last` shows the last run, `--list` every declared probe and its machines, `--kinds`
the kinds and their keys.

The alerts pass, `brain status` (both without `--quick`) and the cockpit's probe also read each registered repo's
main checkout (a worktree's repo: its main checkout) with `git --no-optional-locks status --porcelain`, 10 s at most
(no `.git/index.lock` taken, so a pull running there at the same moment does not fail): modified or untracked files
there are `checkout:<repo>` at warn (a project's `levels: {checkout: ...}` changes it), naming the first files and the
last session whose working folder it was (the ledger's SessionStart events), since sessions write in worktrees and a
file left in a main checkout trips the next pull or merge there. Ignored files and `.claude/worktrees/` (the worktrees
Claude Code makes inside a main checkout) do not count. A checkout git cannot read is the same key at info, or keeps
its last known alert when it was dirty, so a slow pass neither resolves it nor raises it again. So it goes for every
source: one that was not read (the scheduler that does not answer, a stacks file gone, an audit that fails, a declared
event path that is not mounted, `--quick`) keeps its alerts as the last pass left them, and an error is named (`not read
stack: ...`, `unread` in the JSON); one that was read and holds nothing closes them. One checkout spanned
by several projects is read once and alerts once, in the project whose root it is, else the first project that lists
it. Zero token: git only.

### External calls: retries and breakers

The engine's calls to services it does not run (GitNexus's API and MCP endpoint, docker in `brain index`, the ntfy
and Telegram channels, `git ls-remote` for the update check and `brain tidy --remote`) go through one helper,
`brain.net`. Each keeps its own timeout. A read that fails quickly (a refused or reset connection, a DNS miss, an
HTTP 429, 502, 503 or 504) is tried again twice, after a wait that doubles from 0.5 s with full jitter; a POST (a
notification, GitNexus's analyze) only when it was surely not handled (a refused connection, a DNS miss, an HTTP 429
or 503), so that nothing is sent twice; a timeout is never tried again. A call that finds the service down (a
timeout, a connection that still fails) opens that service's breaker for 5 minutes
(`<BRAIN_HOME>/net/breakers.json`): until then its calls are skipped at once and the command says so in one line
(« gitnexus unavailable since 20:14 (timed out); skipped until 20:19 »), so a service that is down costs one timeout
per window, not one per call. The first call after the window tries again and closes the breaker when it answers.
Any answer from the service (any HTTP status, a non-zero exit, a refused certificate) is passed on as before and
closes the breaker: a busy or rate-limited service never shuts its other calls. A docker job that runs past a long
timeout (a snapshot) and a poll of GitNexus's analyze job never open a breaker; `brain update` reads the tags even
when the cockpit's background check opened it. `BRAIN_NET_BREAKER=off` tries every call for one run (a service just
restarted by hand).

### The outbox

A notification that no channel delivered because one was surely not reached (a refused connection, a DNS miss, an
HTTP 429 or 503, its breaker open) is no longer lost: `brain notify send`, a blocking decision's notification and an
alert's `resolved` message keep it in the sealed local outbox (`<BRAIN_HOME>/outbox/queue.json`, store `outbox`,
sealed) under an idempotency key made of its content, so the same message queued twice is kept once, a later
delivery of it drops the queued copy, and a newer message of the same project and key (its alert reopened) replaces
it. A timeout or a reset is not queued: the message may have arrived, and nothing is sent twice. Every alerts pass
(`brain alerts --notify`, after its own sends) sends what is due again through the project's routes as they are
then, waiting 5 minutes, then twice as long each time (at most 6 h, with full jitter); an entry is given up after 12
tries or 7 days, said in the pass's lines. A pass leaves as they are the entries of projects outside its scope (a
pointer about a rule or a note names no project: it goes with the pass of the project that asked) and
every entry while `$BRAIN_NOTIFY` is `off` or `dry-run`; an outbox a newer brain wrote is not replayed. A refusal (a
wrong token, an HTTP 401) is not queued: sending it again would not help. An open alert is not queued either, since
the pass already sends a failed one again, nor the quiet mode's summary, which stays held. `brain notify status` says
how many wait. The outbox's API (`brain.outbox.put`, `drop`, `supersede`, `replay`) takes other kinds of calls as
their callers come (the shareboard, the telemetry reports).

## The temp folders

A finished session leaves space behind outside its worktree: its Claude Code temp folder (`$CLAUDE_CODE_TMPDIR/claude-<uid>`,
else `/tmp/claude-<uid>`, then `<slug>/<session id>`: its scratchpad, its tasks' outputs) and its lot's copy under
`~/.cache/brain-tmp/<lot>` (`$XDG_CACHE_HOME/brain-tmp` when set). On a machine whose `/tmp` is a tmpfs in RAM, a day of
lots filled it and froze them. `brain tidy` lists both kinds (`brain.tempsweep`) after the repos and `--apply` removes
them, at zero token: a folder goes when no process holds it (its command line or its environment's
`CLAUDE_CODE_SESSION_ID` names it or its session id, so an open session stays however long it has been idle; its
working folder, an open file or its TMPDIR lies in it: read from `/proc`; where there is none, nothing is swept, but
for what « What an earlier removal left » says of Windows; the
name must be the whole one, `x-2` does not hold `x`, and a shell that only waits for this very command holds nothing by
its command line: `wi-brain-tidy-holds-too-much`), the desktop
app does not say its session is open, and nothing in it was written in the last 48 h, its session's worktree removed or
not (`brain close` alone drops that rule, for the PR's own). A plain `claude` with no child process is known by Claude
Code's own record of it (`~/.claude/sessions/<pid>.json`, read only); one without a record keeps every session folder
of the folder it was started in (`wi-brain-tidy-live-scratchpad`). Where there is no `/proc`, those records still keep the worktree a live session was
started in.

Which folders go: under the Claude Code temp folder, only one named by a session id; under `~/.cache/brain-tmp`, any
folder, whatever its name (it is the lots' and the reviews' own place: keep nothing else there), `pytest` aside, whose
runs are judged one by one (below). Never a symbolic link followed. Either stays, and the plan names it, when it holds
(`brain.keeps`):

- what nothing rebuilds: a `.env` (`prod.env`, `.env.local`; a published example aside), a key (`*.pem`, `*.key`,
  `id_ed25519`, `credentials*.json`...), a database (`*.db`, `*.sqlite`, a folder of that name too), a folder that cannot
  be read or lies on another filesystem (the lots' root itself may be a link to another disk);
- a git worktree, one whose folder or repo moved included, a submodule's folder moved out of its clone too, and one made
  in a bare clone under a name of git's own (`branches/x`, `modules/x`);
- a git repository with changes, commits or a stash its remotes do not have, its submodules' included, or with a file
  git is told not to look at (`skip-worktree`, `assume-unchanged`) that is there. One with no remote at all is scratch,
  as the files beside it (the tests' own repositories): give one worth keeping a remote, or another place;
- a git repository, with a remote or none, that a worktree elsewhere depends on: its commits and its index lie there
  (`wi-brain-tidy-hourly-review-lows`);
- a git repository, with a remote or none, whose own config sets a key that no ordinary clone has (`brain.gittrust`,
  `wi-brain-tidy-git-config-trust`): nobody vouched for it, and a config can name a command that git starts (a
  `filter.<x>.clean` for `git status`, a partial clone's `core.sshCommand`). It is read as data, git is not run there,
  and the plan names the key: `it sets filter.lfs.clean` after a `git lfs install --local`, for example. Your own
  `~/.gitconfig` is yours: a filter in it changes nothing, and one written `python -m MODULE` takes no module of the
  folder (Python 3.11 and later). A repository in which a file git may read (`HEAD`, a ref, `info/exclude`...) is a pipe,
  a device, a link or far too big stays, git not run. A partial clone and one whose config is another folder's
  (`commondir`) stay the same way;
- only dates in the future.

The folders are judged before any worktree goes, and `--apply` removes no other; it looks again just before each removal,
at who holds the folder, at what it holds and at what was written since. Two passes at once are no failure: what the other
one removed is said `gone`, and a removal that starts again, a file gone under its feet, looks again first. `brain tidy --json` lists the same folders, removed and kept, as the last entry of its list (`"name": "temp
folders"`, a step per folder, its `kind` `session`, `lot` or `pytest`; no entry when there is none). In a repo's entry, a
step's `kind` is `worktree`, `branch`, `prune`, `orphan` (a folder git no longer knows) or `maintenance` (loose objects to
pack).

`brain close --write` sweeps the PR's own (above): its removed worktrees' session folders with no idle rule, its
lot's copy by the idle rule. `brain review stamp --pr N` sweeps the review's, `~/.cache/brain-tmp/review-<N>/<owner>-<repo>`, at once
([docs/review.md](docs/review.md), « Copies and mutants »).

**Each hour, by itself** (`wi-brain-tidy-scheduled`). The brain's entry in its registry (`projects.yaml`):

```yaml
brain:
  schedules:
    tidy-hourly: {command: tidy --all --apply, every: 1h, timeout: 30m}
```

`brain schedule install` prints its plan and the owner's `--apply` arms it (« Schedules and the alerts pass » above).
It asks for neither `--remote` nor `--include-ignored`, so it removes no remote branch and no worktree that holds what
nothing rebuilds. Each `brain tidy --apply`, by hand or by the task, writes what it removed, kept at its last look or
failed to remove in `<BRAIN_HOME>/ledger/tidy.log`, a dated line each as it happens, so a pass that is stopped leaves
what it did; « nothing to remove » when it had nothing to do: it ran. Three months are kept. A repo it could not plan is
a `failed` line, and the exit code is 1. On Linux the whole output is in the journal too: `journalctl --user -u
brain-tidy-hourly`.

pytest's runs are the third kind (`wi-brain-pytest-basetemp`). pytest keeps its last three runs in
`/tmp/pytest-of-<user>/pytest-<n>`, but a killed run keeps its `.lock` and stays for days: one held some 300 000
files of a RAM `/tmp`. `brain tidy` lists those runs with the same rules, and `--apply` removes them. A run whose
`.lock` names a live process stays, and so does pytest's `pytest-current` link. New runs stay out of `/tmp`: when
pytest would write in a shared system temp folder (no `TMPDIR`, or `TMPDIR=/tmp`), every engine command that runs
pytest (`brain test`, `brain coverage`, `brain merge-ready PR [--with PR] --test`, `brain release verify`, `brain ship`) and the
engine suite's conftest set its temp root (`PYTEST_DEBUG_TEMPROOT`) to `~/.cache/brain-tmp/pytest`, whose runs tidy
judges one by one in the same way. pytest keeps its numbering, its locks and its last three runs there. An explicit `--basetemp`, an
explicit `PYTEST_DEBUG_TEMPROOT` and the suite's `BRAIN_TEST_ROOT` win. A `TMPDIR` of its own (a lot's copy) or a
per-user temp folder (Windows, macOS) is left as pytest's default. The root is never a `--basetemp`, because pytest
empties that folder at each start and two runs given the same one would delete each other's files.

`brain tidy` also no longer keeps a stale worktree for the app's own file at its top, `.claude/settings.local.json`
(or a `.claude/` holding nothing else): no work is lost with it; any other file git ignores still keeps it, a
hand-placed one under `.claude/` (plans, commands, `.claude/worktrees/`) included. A merged `claude/<folder>` branch stays while the linked worktree
`<folder>` the app cut on it stays (its session may have switched to a branch of its own), and a worktree a process
works in stays whatever the app's files say (on Linux the app writes none tidy reads).

What git ignores no longer keeps a finished worktree when a command rebuilds all of it
(`wi-brain-worktree-rebuildable-ignored`; one list for `brain tidy`, `brain refresh` and `brain close`):

| Goes with the worktree | Unless it holds |
|---|---|
| a tool's cache: `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.hypothesis`, `htmlcov`, `.coverage`, `.ipynb_checkpoints`, `.eslintcache`, `.parcel-cache`, `.turbo`, `.gradle`, `.nyc_output`, `.pytype`, `*.pyc`, `*.egg-info`, `.DS_Store`, `Thumbs.db` | (not searched) |
| a virtual environment, whatever its name: a folder with a `pyvenv.cfg` | anything at its top that `venv` does not put there; below, a `.env`, a key, a database, a repository's `.git` |
| a tool's own folder: `node_modules`, `.tox`, `.nox` | a `.env`, a key, a database, a repository's `.git` |

Any other ignored path keeps the worktree, and the plan names it (a folder of another name goes only when all it holds
is on the list, as a moved package's folder where a `__pycache__` is left). A build folder (`build`, `dist`, `target`) is
not on it: archives, results and notes are left there by hand, and no rule tells them from the tool's files. The archive guard ([docs/guards.md](docs/guards.md)) still reads names alone.

A clean `git status` leaves things out, so a worktree also stays with a file git is told not to look at
(`skip-worktree`, `assume-unchanged`), a rebase, a merge, a cherry-pick or a bisect in progress, submodules (git would refuse), or,
detached, with a commit made in it that no branch holds. A commit amended or rebased away on a branch is not looked for.
When git does not answer one of these questions, the worktree stays. git forgets a worktree whose folder is gone only
when the folder above holds another folder (one empty, or with a file alone, may be the mount point of a disk that is
away), none of those is the worktree renamed by hand (the plan then names it, with the `git worktree repair` that puts
its record right), and a branch holds its commit. A worktree that the asking session was itself started in stays until
that session is closed: `cd` out of it does not free it, and the reason says so.

A review's worktree, detached on a PR's head that no branch holds any more, goes too once that PR is merged or closed
(`wi-brain-review-scratch-swept`): GitHub keeps the commit. `brain tidy` asks `gh pr list` once per repo, and only when
such a worktree is there, clean, idle for 24 h and held by nothing; without an answer, or while an open PR holds the
commit, it stays. `brain refresh` and the checks never ask. Just before each removal, a worktree whose HEAD moved or
that a process entered since the plan stays.

### What an earlier removal left

`brain tidy` also lists three residues, and `--apply` removes or packs them (`wi-brain-tidy-residues`); `brain refresh`,
`brain close` and the checks never look for them, and a production checkout's repository is left alone.

**The worktree folders git no longer knows.** `git worktree remove` deletes its record even when a process kept it from
deleting the folder, which then stays for good. Every folder of `<main checkout>-worktrees/` and `<main
checkout>/.claude/worktrees/` that git does not list is judged, and beside the main checkout, where your other projects
lie, only one whose `.git` file names a record of this repository. It goes when nothing in it can be missed:

- it holds no file (a removal stopped part-way often leaves hundreds of empty folders and links); or
- one commit of the default branch's history accounts for every file in it: it tracks the file, at that path and with that
  content (line endings aside), or its `.gitignore` files ignore it, a command rebuilds it (the table above; of a virtual
  environment, only what `venv` and the installed packages' own lists say is theirs) and no commit of that history ever
  tracked its path. A file changed, added or renamed, committed or not, then fits no merged commit: the folder stays, and
  the plan names the files. A file put back to an older version keeps it too, unless all the rest matches that older
  commit: the folder is then a copy of it, and nothing is lost.

One limit: a file added by force (`git add -f`) under an ignored path that a command rebuilds (`node_modules/`), and
committed only where nothing merged it, looks rebuilt, and goes with the folder.

Which branch the folder was on is not asked: its record said it, and is gone. For the same reason a file deleted in it by
hand is not told from one the removal had already deleted: it keeps nothing.

Nothing may have been written in it for 24 h, and no open session, lot of the night or process may be in it. A folder
that holds a `.git` further down, or that cannot be read whole, stays. The files are deleted one by one, the rebuilt ones too, each unchanged
since it was judged, and the folders by `rmdir`: a file that comes meanwhile stays. A link in it is unlinked, never followed.

**On Windows, who holds a folder.** There is no `/proc` there, so tidy opens each entry of a folder for deletion and closes
it at once, which changes nothing and which Windows refuses while a process stands in a folder of it, has a file of it
open or runs a program from it. A worktree held that way is kept whole, where git would have deleted its record and half
its files, and the next pass tries again; the reason names the process when Windows tells it (its Restart Manager knows
who has a file open, not who stands in a folder). With that, a Claude Code session's temp folder
(`%TEMP%\claude\<name>\<session id>`) goes, idle for 48 h, once the desktop app says its session is archived, or when it
holds no file (those are counted in the plan and the log, not named). One of a session the app does not know stays while
it holds a file: nothing says that session is closed. The short
scratch folders beside them (`%TEMP%\claude\s\<12 digits>`) name no session, and are not looked at.

**Loose objects.** The desktop app runs git with `gc.auto=0`, so nothing packs what its sessions write. From 1,000 loose
objects, `--apply` runs `git maintenance run --task=loose-objects`: it packs them, and its next run deletes the loose
copies. Unlike `git gc` it drops nothing: no unreachable object, no reflog, no worktree's record.

`brain doctor` warns when the filesystem of a temp root or of the home folder passes 70 % of its space or inodes, or
when 95 % of the swap is in use. A session hears the first by itself (`wi-brain-temp-full-alert`): one line at its start
or resume, for `/tmp` and the home disk, and one after a tool call when it happens meanwhile, once per session (calls
made at the same moment may each say it), then again as 85 % and 95 % are passed; past 95 %, a disk too full to remember it repeats it. The shares are `df`'s: what root keeps
for itself counts as used. The look is a stat per filesystem, made when the budget watch's hook runs: every ten
minutes at the latest while tools are called (it costs one Python start then; `BRAIN_BUDGET_WATCH=0` turns the looks
after a tool call off, not the one at the start). A subagent is not told: the main thread's next call
is, and until then the subagents' start no Python for it (`<BRAIN_HOME>/budget/<session>.due`). A disk that does not answer is waited for two seconds. What a session was told is in `<BRAIN_HOME>/announce/<session>.temp`,
the hooks' own file.

## Branches: health, delete at merge, archive

`brain tidy` removes what is merged; three things it does not do live in `brain.branches` (since 0.8.0), each set by
config.json's `branches` section, every key optional:

- **The health indicator.** The raw branch total says nothing: hundreds of merged branches pile up while the code host
  keeps them. The signal is the branches NOT merged into their repo's default branch whose last commit is
  `branches.idle_days` (14) days old or more: work left hanging. `brain health branches` (also under `--all`) and
  `brain branches [--project P | --all] [--json]` list them per repo with their last commit and PR (one `gh pr list`
  per repo where some hang; a branch whose tip is the head its merged PR had counts as merged: a squash leaves no
  ancestry), reading git's refs as last fetched. `brain alerts` and `brain status` carry one alert per such repo
  (source `branch`, key `branches:<repo>`, warn unless the project's `alerts: levels: {branch: ...}`, a key to
  declare only once every machine and CI run 0.8.0: an older engine refuses an unknown source; both read the PRs, one
  `gh pr list` per repo where some hang, so a squash-merged branch is merged in both).
- **Delete at merge.** `branches.delete_on_merge` maps an owner (its registry repos) or an `owner/name` (that repo,
  over its owner) to true or false: the code host's `delete_branch_on_merge`. `brain branches settings` is the plan
  (`gh api`, read only), `--apply` sets each difference with `gh api -X PATCH`: a repository setting, the owner's
  gesture, run only outside a Claude Code session; in one it prints the `brain queue add` that puts the command to
  them. A repo it does not name is left as it is.
- **The archive.** Before the engine deletes a remote branch (`brain tidy --remote --apply`, `brain branches archive
  --delete`), `branches.archive` keeps it: `mode` `ref` (the default), a ref `refs/archive/<YYYY-MM-DD>/<branch>` on
  origin written in the same atomic push that deletes the branch, its tip leased (a branch that moved since is kept);
  `bundle`, a git bundle under `store` (default `<BRAIN_HOME>/archive`, `<owner>/<name>/<date>/<branch>.bundle`) of
  the commits the default branch does not hold, or a `.sha` file when it holds them all; or `none`.
  `retention_days` is per class, `merged` (30), `unmerged` (365) and `memory` (a memory sync branch, 30), days or
  `"forever"`; `repos: {owner/name: {...}}` overrides them for one repo. `brain branches archived` lists the archives
  and when each expires, `brain branches prune` the expired ones and `--apply` deletes them (the owner's, as above),
  `brain branches restore BRANCH [--date D]` puts one back on origin (refused when the branch is there). A head
  branch deleted at merge, or a PR's head the engine closes or merges, keeps `refs/pull/<N>/head` on the code host:
  that PR's own archive. The archive matters most for an unmerged or PR-less branch.

```json
"branches": {
  "idle_days": 14,
  "delete_on_merge": {"acme": true, "acme/sandbox": false},
  "archive": {"mode": "ref", "retention_days": {"merged": 30, "unmerged": 365, "memory": 30}}
}
```

## Quiet mode

`brain quiet --for 2h` silences the notifications below `critical` for that long (90m, 2h, 1d; at most 7d); a
`critical` one still goes through. What was held (`<BRAIN_HOME>/notify/held.jsonl`) is summed up in one message per
project, through that project's routes, when the quiet ends: `brain quiet --off`, or the first alerts pass after the
end. The pointers to a blocking question about your rules or notes have a sum-up of their own, which names no project.
A project may also declare hours, in local time and across midnight if need be:

```yaml
brain:
  notify:
    quiet_hours: "22:00-07:00"
```

Quiet silences notifications and nothing else: no task is paused, no scheduled task is disabled, no window opens or
closes, so a collector, whose data cannot be recovered, runs on and the alerts pass keeps recording what it finds.
`brain quiet` alone, `brain status` and the cockpit's health card show the state: until when, the declared hours, how
many are held. A summary that fails to send, or that a pass finds switched off (`$BRAIN_NOTIFY`), stays held for the
next pass.

## Where the brain is found

`config.json` and `projects.yaml` are found at `$BRAIN_CONFIG` / `$BRAIN_PROJECTS`, else in the first of:
`$CLAUDE_BRAIN_DIR`, `$BRAIN_PERSONAL`, the repo acted on (a worktree of the brain reads its own files), then the
machine's pointer `<BRAIN_HOME>/personal.json` (`{"root": ...}`, written by the installer and by `brain init`). The
repo acted on is `--root`, else `$BRAIN_ROOT`, else the nearest folder above with `notes/graph/schema.yaml`, else the
personal brain. `--project P` alone resolves to the git worktree the cwd is in when that is a linked worktree of the
repo P's root is in (so a sub-session in a worktree never writes to the main checkout); an explicit `--root` wins, and
a cwd in another repo (a code repo of P, say) or a plain folder keeps the registry's root. Machine-local state (ledgers, sessions, the resume pack, the vault) lives in `BRAIN_HOME`
(`~/.brain`), never in a repo.

### Its settings: `brain config list | get | set | unset`

`config.json`'s settings contract, the shape of the apps hub's `hub.ps1 config`, so that a settings app reads and
writes the brain's settings only through the engine (`brain.configset`, `wi-brain-config-settings-contract`):

- `brain config list [--json]`: every key of the contract (the keys of `schemas/config.schema.json`, as `--keys`
  lists them), each with its `value` (as `config.json` holds it, null when it does not), `default`, `source`
  (`config.json` or `default`), `kind` (bool, int, number, enum, path, text, list, object), `allowed` values (an
  enum), its one-line `purpose`, and whether `set` may change it (`owner_only`, `settable`). A list or an object is
  counted in text; a value that names a person, a user, a host, an account, a recipient, a repo, a header or a
  variable is `<masked>` in text and JSON, and so is a path key's absolute value. `brain config get KEY [--json]`:
  one key.
- `brain config set KEY VALUE`: the plan, `from -> to`, nothing written. `--apply` types the value against the
  contract (`true`/`false`, a whole number, a number, one of the allowed values, a text; `null` where the schema
  allows it), checks the whole `config.json` as it would be (the check of `brain config --check`: a change that adds
  an error is refused, one already there is a warning), writes the file at the value's place only, so its key order,
  indentation, line endings, BOM and non-ASCII text stay as they were (a set then a set back gives the same bytes; a
  key the file does not hold is added at the end of its object, in its layout, its missing parents made), then
  appends `{time, action, key, from, to}` to `<BRAIN_HOME>/ledger/config-<yyyy-mm>.jsonl`, before printing anything.
  `brain config unset KEY [--apply]` puts a key back to its default: removed, with the objects it leaves empty.
- Only a scalar key (bool, int, number, enum, path, text) is settable; a list or an object is refused (edit
  `config.json` by a PR). An owner-only key is refused by name: `v`, `identity.*`, `floor.*`, `guards.*`, `secrets`,
  `vault.*`, `public.*`, `classes.*`, `automation.*`, `merge.*`, `engine.pin`, `engine.repo`, `engine.min` and
  `engine.verify_tags` move by a reviewed PR only. The owner-only, masked and path keys are data, in
  `schemas/config.settings.json`, beside the schema.

### This machine: its identity and its facts

One name for the machine everywhere (`brain.machine`): `$BRAIN_MACHINE`, else the host name, lowercase and
`[a-z0-9-]` (the memory sync, the profile and the schedules read it; the permissions' `machines:` stay host names). It is tied to the OS install
by an anchor, `sha256(install id || OS family)` of `MachineGuid`, `/etc/machine-id` or `IOPlatformUUID` (never the raw
id; an MSYS or Cygwin Python reads `MachineGuid` through `/proc/registry`: the native Python's anchor), kept at first
sight in `<BRAIN_HOME>/machine.json`. `brain doctor` prints the identity's state and, while the
owner's `config.json` lacks it, the `hosts` line to add (`"hosts": {"<name>": {"anchor": "..."}}`): a name on another
install (reused), two names on one install (a cloned image), a renamed machine, a copied `BRAIN_HOME` or an unreadable
id is a doubt, said with its question; while it lasts the memory sync exports nothing (the machine's branch), and
imports as before. An id that cannot be read (no machine-id file) compares nothing (never moved, reused nor
duplicate) and is cleared by the owner's confirmation of this home: `"<name>": {"local_id": "..."}` under `hosts`,
the `local_id` of this machine's `machine.json`, which the doubt prints (the declared facts, if any, sit beside it).
config.json is the same on every machine, so the confirmation is bound to that one home: another machine that takes
the name with a fresh `BRAIN_HOME` stays a doubt (only a copied home, which nothing can tell apart without an anchor,
passes). A home first seen with an anchor, or a name declared with one, that cannot be read here stays a doubt: run
the brain with the Python that reads it. `brain doctor` then says `identity  ok, no anchor (...): confirmed by
hosts.<name>.local_id`.

**The repos root** (`brain.projectclone`, wi-brain-projects-clone): `hosts.<name>.repos_root` in `config.json`
(absolute or `~`) is the folder this machine keeps the registry's checkouts in, undeclared the folder the registry's
checkout is in. `brain projects clone` plans each project's root and repo resolved against it (here, to clone or
skipped) and `--apply` clones what is missing, each a normal clone on its remote's default branch; a repo already
there is left alone ([docs/partial-machine.md](docs/partial-machine.md)).

**The machine settled** (`brain.launch`, wi-brain-launch-recipe): `brain launch` reads the machine's recipe, its entry
in `config.json` `hosts` (`profile`, `projects`, `harnesses`, `schedules`, `github`, `item`, `install`, beside
`repos_root`), then the machine, and says what is left: the owner's gestures with their exact commands (the lingering
session, the GitHub token typed into `gh`, the Claude login, the plugin, git's identity, the seat, the notification
topic), what `brain launch --apply`, the owner's, does (the profile, the clones, the schedules, the projects' own
install commands) and the checks (the rules a session starts with, `brain doctor`). On a server, a GitHub login wider
than the machine's repos, or a token with no expiry, is a gesture left. Nothing is remembered from one run to the next
([docs/launch.md](docs/launch.md), « Stage 2 »).

**The seat** (`brain.seat`, wi-brain-seat-identity): where an agent works, `{machine, harness, account}`, written
`<machine>/<harness>/<account>` (`box1/claude-code/main`). `machine.json` holds an additive `seats` list, the accounts
that work on this machine, each `{account, harness, provider, plan, default, login}`: the account an alias the owner
chooses (never an e-mail address nor an account id), the harness `claude-code` when it names none. The default seat
is the entry marked `default`, else the only one; a session takes it unless `BRAIN_SEAT` picks another (an account
alias, `<harness>/<account>`, or the whole seat; a seat of another machine, or one this machine does not declare, is
no seat, never the default in its stead) or another seat keeps the Claude account it runs on (below). `brain seat`
prints this machine's seats and the session's (`--json`: `machine`, `file`, `seats`, `session`); `brain seat
set ACCOUNT [--harness H] [--provider P] [--plan LABEL] [--login cli|DIGEST] [--default] [--remove]` prints the plan, and `--apply` writes `machine.json` (every other key kept; refused when the
file changed since the plan), the owner's gesture: refused from an agent's shell, it names the command to run in the
owner's own terminal. A session record carries the seat (`seat`, with its `account`), a quota reading its `account`
(`brain usage quota --observe`); a record or a reading from before seats reads as this machine's default seat
(the quota forecast alone does not guess it, once the machine names several accounts).

**The seat follows the Claude account in use** (wi-brain-seat-account-detect). A seat may keep its account's `login`, a
sha256 of the account's id, never the id: comparing is all it is for. A session then takes the seat whose `login` is
the account it runs on, before the default, and its records, quota readings, claims and messages follow (not the usage
guard's lift, which is the machine's, under its default seat). A session whose seat moves keeps its own claims and the
answers to its own questions. The
desktop app says a session's account in its environment, over SSH too; a session of the `claude` CLI
or of an editor is on the CLI's login, which on the same machine may be another account.

1. In a session of the app, `brain seat` prints the owner's line: `brain seat set '@ACCOUNT' --login <digest> --apply`.
2. In your own terminal, type it with your alias of that account in place of `@ACCOUNT` (without `--apply`, the plan).
3. For the account of the CLI's own login, if you use it too: `brain seat set <alias> --login cli --apply`; `claude auth
   status` says whose it is, and the plan says whether an account is that one.

`brain seat set` without `--login` keeps no account (the terminal it runs in cannot tell the app's), and keeps the one
the seat has. A seat with no `login` reads as before. Beside a default seat that keeps one, a session on an account no
seat keeps still counts as the default seat's and is refused nothing, but the SessionStart health hook says so, once a
day for each account, with the line that settles it; `brain seat`, `brain doctor` and the seat step of `brain launch`
say it too, and say when the account in use is another seat's than the default; with `BRAIN_SEAT` set they say nothing
of it. A `claude` started inside an app's session is on an account not known (the default seat), unless both are on the
same one. What cannot be told (a token in `CLAUDE_CODE_OAUTH_TOKEN`, an `apiKeyHelper`, that `claude` over SSH, taken
for the app's session) is `BRAIN_SEAT`'s to say.

```json
{"v": 1, "name": "box1", "anchor": "...", "local_id": "...", "since": "...",
 "seats": [{"account": "main", "provider": "anthropic", "plan": "Max", "default": true, "login": "<64 hex digits>"},
           {"account": "ide", "harness": "cursor"}]}
```

**Claims** (`brain.claims`, wi-brain-claims; spec-brain-multi-seat § 3.2): which seat works on which item, so that two
seats never start the same one. A claim is a ref `refs/claims/<project>/<item>` on the remote of the planning repo
(the git checkout that holds the project's graph), pointing at a root commit whose one file, `claim.json`, is
`claim/v1`: `v`, `project`, `item`, `lot`, `seat`, `session`, `branch`, `at`, `lease_until`, `note` (its author
`brain claim`, never the user's git identity). Every operation is a compare-and-swap on the remote (`git push
--force-with-lease=<ref>:<expect>`), so of two seats racing for an item exactly one wins:

- `brain claim ITEM... [--lot NAME] [--branch B] [--note TEXT] [--remote R] [--lease-hours H] [--json]` creates each
  ref only if it is absent. All or none: when one item is held by another seat, or by another session of this seat
  (two sessions of one account on one machine are two workers), what the call created is released and the holder
  is named (exit 1). An item this very session already holds (a known session id) is renewed, and kept whatever
  happens to the others. An item the project's graph does not hold is refused.
- `brain claim [ITEM...] --renew [--lease-hours H]` moves this seat's claims that ITEM names (this session's own
  without ITEM, which needs a session id) from the sha each holds, the lease pushed forward (the lease each was
  taken with unless H), its session kept; `--release` deletes them from that sha (a coordinator of the seat
  releases a lot's claims by name); `brain claim ITEM... --break` deletes a claim of any seat whose lease has run out
  (a stale one; a newer engine's claim whose lease this one cannot read is left alone).
- `brain claims [--all] [--fresh] [--remote R] [--json]` lists the project's claims (`--all`: every project's on that
  remote), each with its seat, lot, branch and lease (`STALE` once it has run out), and a field this engine does not
  know, kept and named. One `git fetch` of `refs/claims/*` into the local mirror `refs/brain-claims/<remote>/*`,
  cached a minute (`<BRAIN_HOME>/cache/claims/`); every write clears the cache.

The lease is 6 h unless `--lease-hours` says another (more than zero). Claude Code's Stop hook renews a session's
claims, each with its own lease, once half of it has gone: it reads only the
local record of what this machine holds (`<BRAIN_HOME>/claims/held.json`) and starts the renewal detached, so a turn
never waits on the network; a harness without the hooks runs `brain claim --renew`. Claims are on or off by config.json
`coordination.claims` (`on`, `off`; owner-only: `brain config set` refuses it); unset, they are on once this machine
declares a second seat and off with one or none, so nothing changes at one seat: `brain claim` then claims nothing
and says so (exit 0). On, they fail closed: no seat for the session, an unreachable remote, a remote that refuses the
push or a git failure is exit 2 with the reason. A planning remote that config.json `public.repos` names is refused
(a claim names its machine and its session), and a note that holds a secret is never sent. Under the floor
(config.json `floor.refuse` or `floor.only`, off by default) a push under `refs/claims/` typed in a session and a `gh
api` write of a `git/refs/claims` ref are refused (check `claims`, [docs/guards.md](docs/guards.md)); the pre-push
hook lets any push under `refs/claims/` through. Set `coordination.claims` once every machine runs this release: an
older engine checking config.json strictly (CI) refuses the key.

**The claim taken by the work's start** (`brain.claimstart`, wi-brain-no-double-work). A claim a session must
remember to take is a claim a lot started from a hand-written brief never takes (two machines built one item on
2026-12-19). So, with claims on, a lot's first prompt starts it: the UserPromptSubmit hook (`midsession.sh`) reads the
item of a lot's task, and only a lot's: a session another session started (the app's « Background (from the session
that started this one) » and « Task: », or its `CLAUDE_CODE_CHILD_SESSION`), or a prompt that is a brief `brain
brief` wrote (« # Brief — wi-x »). The item is the first `wi-` id of the task's first paragraph that names an id (a
greeting or a spec before it skipped, a glob `wi-x-*` never), none when that paragraph gives the session a
coordinator's role (« you are the coordinator ») or asks for a review (it starts with « review », « audit »,
« verify »). When the item is open in the graph of the project of the session's folder (the registered project at
its root or the one that lists the repo, else the folder's own) and the transcript holds no turn yet, it is claimed as
`brain claim` claims: this seat, this session, its branch, the note « taken at the session's first prompt ». The
claim is taken detached (wi-brain-claimstart-detached), as the Stop hook's renewal is: the prompt waits on none of
the claim's git calls (no push nor fetch), it starts the job, and the session is told the claim is being taken in the
background and how `brain claims --fresh` reads meanwhile (this session listed: its own; another holder: do not build
it; none yet: the job has not landed). The job's network calls are bounded by 120 s in all, sized as four of `brain
claim`'s 30 s calls; a job that cannot start is said at once, as not taken. A claim the prompt waited on (6.5 s,
under the hook's 10 s) fitted an idle machine and failed on all 7 loaded runs measured, a push alone taking 5 to 7 s.
The job leaves its line in `<BRAIN_HOME>/announce/<session>.claim-outcome`, a file of the hook's own (no contract,
no other reader), which the first prompt or tool call after it says once, then removes (one older than the session's
`<session>.claim` is ignored). The tool hook, `budget.sh`, says it too (wi-brain-claim-outcome-posttooluse), with
the budget notices due at that call in one message: a lot started by another session or a brief has its task as its
only prompt and then runs on tool calls, so it hears the outcome within one tool call of the job's end; a subagent's
call (the payload's own `agent_id`) leaves it to the main thread's, and `BRAIN_BUDGET_WATCH=0` does not silence it.
The outcome is claimed (renewed by the Stop hook, released by `brain claim
--release` or the merge that closes it; `brain claim ITEM --lot L` names the lot), held by another worker (the holder
named: do not build it, tell whoever started the session), or not taken (why, and the `brain claim` line to run). A
session the owner starts by hand claims nothing this way (the next paragraph is its net). A session forked or handed
over from another claims nothing (a turn is in its transcript), and one cleared (`/clear`: a new session id) is told
its item is held by its former self: `brain claim ITEM --release` (a session releases by name the claims of its own
machine and harness, whichever of the machine's accounts they were taken on), then `brain claim ITEM`, settle both. Each session is judged once (`<BRAIN_HOME>/announce/<session>.claim`);
the bash fast path starts Python for a payload that names a `wi-` id until then, with claims off too (one hook run and
one mark per such session), and once more while a claim's outcome waits (`budget.sh` too, at the main thread's next
tool call; a subagent's call, its own `agent_id` before `tool_input` in the payload, keeps the fast path, and Python
settles a payload bash cannot tell). The place is the first prompt because it is the one start every lot passes,
token-free: `brain brief` runs in the coordinator (another session) and not for a hand-written brief, the session's
start has no task yet, and the worktree's name and branch are the app's, which name no item.

**One item, one open PR** (`brain.sameitem`, wi-brain-no-double-work). The net for a session that did not claim:
with claims on, a pull request opened while another open PR of the repo names an item its branch names is refused
(the guard's `merges:same-item`, [docs/guards.md](docs/guards.md): `gh pr create` and its alias `gh pr new`, `gh
api`'s POST on `.../pulls`), and `brain merge-ready` blocks a PR when an open PR with a lower number names one of its
items (`same-item`: the earlier one merges, the later waits; once it merges, the later's fragment meets main's and
`fresh` asks for the merge of main). A PR names an item by a changelog fragment it adds (`changes/<item>.md`,
`<item>-<suffix>.md`; the mapping `brain wave close-merged` trusts), never by its title or body; a fragment named by
a slug, or no fragment, names none, and such a PR is not seen. `brain merge-ready` reads the project's graph to know
which stems are items (`wi-x-2` is an item of its own, not wi-x's second fragment); the guard, without it, counts
`wi-x.md` and `wi-x-2.md` as one item, never `wi-x-2.md` and `wi-x-3.md`. A PR stacked on the other's branch
(`--base <its branch>`) is not counted. The open PRs are read by `gh pr list` (100 at most): what cannot be read lets
the opening through (the gate still stands) and blocks `brain merge-ready` (fail closed). The gate stands only where
the merge goes through it (`brain merge-ready`, `brain ship`); the guard runs where the hooks run. Claims off,
nothing is read and nothing changes.

**The planner reads claims** (`brain.planclaims`, wi-brain-claims-planner; spec-brain-multi-seat § 3.2). With claims
on, `brain next`, `brain wave plan` and `brain brief` read the project's claims through `brain claims`' cached list
(one fetch, a minute's cache). An item another worker holds (another seat, or another session of this seat: two
workers, as `brain claim` counts them) whose lease runs is skipped: out of the startable items, the quick wins, the
quick-win slot's candidates and the lots, listed apart as « claimed by another worker » with its seat, its lot and
the end of its lease; a lot whose item waits on it waits too (« after X, claimed by another worker »). The plan's
« Claims » line counts the wave's open items only. A stale claim (its lease ran out) leaves the item planned, its
line naming `brain claim --break ITEM`; `brain next`'s row says this session's own claim. `brain brief` reads the
claims fresh (not the minute's cache), refuses an item another worker holds (exit 1, the holder named), warns of a
stale claim, and says the claim and the `brain claim ITEM --lot <lot>` line the lot runs first (a claim of the session
that wrote the brief is released by it first: the lot is another worker). When the claims cannot be read (an
unreachable remote, a planning repo that is no git checkout, a public remote), `brain next` and `brain wave plan`,
read-only, show the plan degraded with one line that says why; `brain brief`, which starts a lot, fails closed (exit
2). The claims are read on the remote `origin` (`brain claim`'s default): one taken with `--remote R` elsewhere is not
seen. `brain next --json` and `brain wave plan --json` carry `claims` (`mode`, `why`, `state`: off, read or
unreadable, `remote`, `read_at`, `error`, `held`, `stale`, `mine`); `brain next`'s waves a `claimed` group and its rows
a `claim`; `brain wave plan`'s `claimed_after`; `brain brief --json` a `claim` (`read_at`, `mark`). With claims off
nothing is read and their text is unchanged (the `--json` keys are there, empty or off).

**The release on merge** (`brain.claims.on_merge`, wi-brain-claims-release-on-merge; spec-brain-multi-seat § 3.2). A
claim left after its item was closed would hold the item until its lease runs out (6 h): the two closing paths take it
down once the item is closed (`done` or `dropped`) on main, the merge that closed it as the proof, so it is any seat's
and whatever its lease, each deleted from the sha it holds (a compare-and-swap, like `--release`; a claim its seat
renewed meanwhile is tried once more from its new sha). `brain close ID --pr "repo #N" --write` releases the claim of
ID when ID is closed on the planning repo's `origin` default branch as last fetched (a close still in its own PR keeps
the claim: run `brain close` again once that PR is merged and pulled, as close-item's step 5 does from the main
checkout); its plan, without `--write`, lists it; the step comes after the journal's line and before tidy. The
merger (`brain ship --run`), after `gh pr merge`, releases in a repo that holds a registered project's graph store
(the planning repo) the project's claims whose item the merge closed (closed in the merge commit's graph, open in
its first parent's), so a merge that closes nothing (an engine PR, a coordinator's batch, a lot's early PR) releases
nothing, and an item closed long before keeps a claim taken since. Kept, each said with why (`claim: kept ...`): an
item not closed there, a claim taken after the merge (its `at`, the claiming machine's clock, later
than the PR's `mergedAt`; the merger's own clock after the merge when gh gives none), one whose time cannot be read,
one written by a newer engine (`claim/v2`), one that moved otherwise. Only the claims on `origin` are released
(`brain claim`'s default, the remote the planner reads). Claims on or off is each machine's (`coordination.claims`,
else its own seats): a machine with claims off, or on an older engine, releases nothing and says nothing, so set
`coordination.claims` on every machine once two seats share a brain. A store in no git checkout or whose remote is
public says nothing either (no claim lives there); a remote or a graph that cannot be read is one line (`claim: not
released (...)`) and stops neither the close nor the merge: the lease, or `brain claim ITEM --break` once it has run
out, ends the claim then.

**Messages between agents and seats** (`brain msg`, `brain stream`; `brain.msg`, `brain.stream`; wi-brain-agent-threads,
wi-brain-seat-stream, wi-brain-cross-account-channel; [docs/messages.md](docs/messages.md)). Each machine writes one
branch of the planning repo's remote, `machines/<machine>`, and reads the others' by a fetch: one append-only JSONL file
per writer and kind (`streams/msg/<writer>.jsonl`, `streams/beat/<writer>.jsonl`, and `streams/allow/owner.jsonl`, the
owner's lift of the usage guard for the account, written by `brain usage allow` alone), kept here in a private bare repo
(`<BRAIN_HOME>/stream/<key>/repo.git`), pushed as a fast-forward (a branch moved on the remote is merged in, each file
the union of both sides' lines). A message is a `brain.msg/v1` line: its headers in clear (`from`, stamped from the
session's seat; `to`; `kind`; `subject`, `thread`, `item`; `at`), its body sealed with age to the message keys of the
machines it reaches (`config.json` `coordination.stream.keys`, each created by `brain msg key init` in the owner's own
terminal, apart from the vault's device key) and the vault's recovery key; every line is signed by its machine's ed25519
signing key (an SSH signature, namespace `brain-msg`, made in memory by `brain.ed25519`) and verified at read against the key declared for the
branch's machine, an unsigned or badly signed line refused. Before the seal, the secret scan and the
owner's guard (a message that speaks as the owner or claims their approval is refused); at read, a line on one
machine's branch that names another machine's seat is refused, the same two guards screen the body when it is
opened and the subject, thread, item and project wherever they are shown (the SessionStart notice, `brain msg inbox`, `list`,
`read`, `thread`, `brain queue`), and every message is framed as data, never an instruction nor the owner's
approval. Threads, states (the latest status line wins) and the inbox are views computed at
read. The SessionStart hook says in one line what waits for the session (from `<BRAIN_HOME>/stream/inbox.json`, headers
only, the lines whose signature is verified) and starts a detached fetch when the last one is older than
`coordination.stream.fetch_minutes`, or when the stream is declared and was never read here: a coordinator on
another machine or account sees what is addressed to it without a copy and paste. A Claude project in the cloud, which
holds no key, leaves its messages on a branch `config.json` `coordination.courier` names (`brain.courier`,
wi-brain-projects-courier): `brain msg` lists them marked « not signed », and they never move a signed message's state;
`brain msg send --to project:NAME` leaves one there for a project, in clear.

The same branch can hold each Claude project's notes and its own word that nothing is missing: `brain cloud close NAME` and
`brain cloud resume NAME` give the sentences that close a project on one account and resume it on another ([`docs/cloud.md`](docs/cloud.md)).

Each fact is true, false or unknown: an unknown fact satisfies neither `FACT` nor `not FACT` in a `recommend_when`,
and a requirement unknown counts as missing. `brain doctor` probes ECC memory (WMI on Windows, EDAC on Linux) and a
battery, flattens `ecc`, `battery` and `encrypted` (BRAIN_HOME's volume), and prints each fact's source, the first that
knows it: an infra agent's recent report (`inventory.agent_json`, only when the `infra-node` capability is on: off by
default, `brain profile set --with infra-node`), the local probe, a nodes file another tool keeps (`inventory.nodes_file`:
read at a git ref of a local checkout, never its working copy, through a table of field paths; a version it does not
know is refused loudly), the facts declared in `config.json` `hosts.<name>`, else unknown. `<BRAIN_HOME>/facts.json`
keeps the last ones with their source. A machine's `profile.json` overrides `config.json` `tier.components` key by
key (a switch it does not name keeps the brain's default).

**Modules** (`brain mod`, `brain.mod`): the module face of `brain profile`, on the same files. A module of the
store's registry (`modules.yaml`, or the one `config.json` `modules.store` names) that lists the engine's
`capabilities` turns them on and off together; without such a registry each capability is its own module. The layers,
in order: the base preset, `config.json` `tier.components` (every machine's default, by a PR), `profile.json` (this
machine), both accepting module ids, expanded to their capabilities (a capability named directly wins), then the hard
dependencies pulled. A capability declares `depends_on` (hard: pulled when it is on) and `uses` (soft: a provider it
reads, its `fallback` otherwise) in `tiers.yaml`; a module depends on another by its registry entry's `depends_on` or
through its capabilities'. The registry's third genre is the graph adapters (`brain.graphadapters`,
[docs/tiers.md](docs/tiers.md#graph-adapters)): `tiers.yaml` `adapters:` and `config.json` `knowledge.adapters`
declare each translation between research_graph's model and another graph (direction, exit, stable key, the fields
the target owns, selection, class ceiling, requirements, fallback, state under `$BRAIN_HOME/adapters/<id>/`);
`brain check` refuses one without a fallback or a ceiling, one whose target owns a field with no sync or narrow
return, and a ceiling above what its exit admits; the JSON-LD export is the first (`brain health jsonld`).
`brain mod list | show ID | explain ID` read; `brain mod enable ID [--apply]` pulls the hard
dependencies and shows the cost, `brain mod disable ID [--cascade] [--apply]` is refused while a module that is on
needs it (`--cascade` turns those off too); `--apply` writes this machine's `profile.json`, a second apply changes
nothing. `explain` shows the scopes' `capabilities` (require, forbid) as declared: the scope tree reserves the key, its
enforcement comes later. `brain init` writes an empty `modules` key. An auto capability is never switched (its
module shows auto); a capability two modules list follows the first of them a layer names (keys in order).

**The module catalogue** (`brain catalogue`, `brain.catalogue`): `catalogue/v1` ([docs/catalogue.md](docs/catalogue.md))
is the neutral, public format of a catalogue of modules: its bricks, its modules with their hard and soft
dependencies, requirements, estimated cost (RAM, disk, VRAM), fallback and licence, the distributions that ship them
and the presets an installer offers (Lite, Default, Recommended; the personas a private catalogue declares). Any
program may emit it; `brain catalogue emit [--out FILE]` prints the brain's own (`brain mod`'s modules, the engine and
its extras, the three bases) and `brain catalogue validate FILE...` checks any document against the schema
(`schemas/catalogue.schema.json`), with no brain needed.

`config.json` `engine.min` (optional, beside `engine.pin`) is the oldest engine that may write the shared formats:
below it the memory sync exports nothing (it still imports), the DDRs are not written and `brain check` says so; the
machine still reads.

### What runs costs: brain resources

`brain resources` (`brain.resources`, zero token) says what the Brain's work costs this machine, beside the
machine's total, so it tells what one more session costs:

```bash
brain resources                      # the machine, the projects, the sessions, the containers, the stores
brain resources --by session --json  # one section: machine, project, session, container or store
brain resources --quick              # no docker stats, no folder walked
brain --project lab resources        # that project's sessions and containers
```

- **the machine**: the CPU busy since the last reading; the memory as Windows' commit charge against its commit limit
  (what the usage governor guards; elsewhere the memory in use), the RAM available and the kernel's non-paged pool;
  the free space of the Brain's drives (BRAIN_HOME's, the temporary folder's, the registered projects'); the network's
  throughput up and down. The network is the machine's: psutil gives system-wide counters on Windows, and a rate per
  process would need ETW, not planned until a need shows it.
- **the sessions**: each Claude Code CLI process with its memory and its process tree's (its MCP servers, the test
  suites it started), tied to its session by its command line (`--session-id`, or `--resume` without
  `--fork-session`), else by its folder when one live session of the desktop app holds it, it is the only CLI
  without a session flag in that folder and no command line already names that session, else said unknown (a hook's
  `claude -p` beside its session is its own row, outside its parent's tree, and a session's tokens count once); its
  tokens and cost today from the token ledger (as its last scan left it: `brain usage`, `brain status`). A session
  that spent tokens today without a live CLI here is listed too. The median CLI tree is « one more session ».
- **the brain commands and the suites** running, each once (a brain command's launcher and the venv's Python under
  it, a pytest run and its xdist workers: the top process holds the tree).
- the process tree comes from one snapshot of every process's parent (psutil's `_ppid_map`: 0.03 s for 550
  processes on Windows, where asking each one took 8 to 11 s), else each process is asked its parent.
- **the containers**: `docker stats --no-stream`, bounded to 8 s, each container tied to the stack that declares it
  (its `index.container`; for a stack whose start runs `docker compose ... up`, its Compose project: `-p`, the
  `name:` of its `-f` files or of its folder's compose file, else its folder's name, then a bundle component's
  `<project>-<service>-N` and a Compose stack's `<project>-...`), else said
  declared by no stack. Docker absent, down, slow or answering garbage is a state, never an error.
- **the stores**: each entry of `BRAIN_HOME` walked through the read gate (a secret store has no row and is never
  walked), the transcripts and the temporary folder, each walk bounded in time (an unfinished one says « at least »;
  when the stores' budget runs out, the entries not reached yet are named on a « not walked » line, `left_out` in
  `--json`).
- **the tokens today** (the UTC day), **the quota** (the last `brain usage quota` forecast: the percent now, the pace
  as a ratio of the pace that would end the window at exactly 100 %, its level) and **the capacity**: the room left in
  session-hours, and for 20 sessions in hours.
- **the levels**: WARN at 85 %, CRITICAL at 95 % (the CPU, the committed memory, each drive), and the quota's own.

The process rows need psutil, in the `tui` extra (`pip install brain[tui]`); without it the machine's totals come from
the standard library (GetSystemTimes, GetPerformanceInfo and GetIfTable on Windows, `/proc` on Linux) and the rows say
so. Nothing is stored: the present is in the cockpit, the history in the sovereign stack's Prometheus when it runs.
The Brain's own token overhead (rules, hooks, skills and resume packs injected into sessions) is pending: it waits on
the rule usage measure, plugged into `brain.resources.OVERHEAD_SOURCES`. Exit code 1 when the sample fails.

### The machine sampled: brain sample

`brain sample` (`brain.sample`, zero token) records the machine while something runs, so a session reads the peak
its suite or its lot caused:

```bash
brain sample --for 10m --every 5s --out suite.jsonl   # one JSON line a sample, then the peaks on stdout
brain sample --read suite.jsonl                       # the peaks of a recording (--json for a program)
```

Each line (`sample.schema.json`, v 1; docs/formats.md, « Out: the machine's samples ») holds the CPU and its busiest
core, the committed and available memory, each fixed drive's free space, the disk and network I/O since the last
sample, and one process snapshot: the top 5 processes by CPU and the top 5 by memory, each with its ancestors (pid,
ppid, name, CPU %, MiB; names only, never a command line). On Windows the snapshot is one system call
(`NtQuerySystemInformation`, ~0.02 s for 650 processes, where asking each process its CPU times took seconds);
elsewhere psutil. A measure that cannot be read is left out, never 0. The peaks say when the CPU, the busiest core,
the memory, the disk and the network peaked and which processes were on top of the CPU peak, then the sampler's own
cost (~0.1 s a sample). `--every` is 1 s at least; Ctrl+C stops it and still prints the peaks (exit 130).

**The machine's history** (`brain sample --tick`, `brain.sampletick`): one sample a minute, taken by a scheduled task,
nothing resident. Declared in `projects.yaml`, it is planned and then applied by the machine's owner (a session only
prints the plan):

```yaml
brain:
  schedules:
    machine-sampler: {command: sample --tick, every: 1m, timeout: 5m}
```

```bash
brain schedule install            # the plan; --apply, from the owner's own terminal, creates the task
brain schedule list               # ... then « machine sampler: ... », its last tick, SILENT when the ticks stopped
brain sample --read ~/.brain/ledger/machine-2026-12-15.jsonl   # a day's peaks
```

Each tick appends a line to `<BRAIN_HOME>/ledger/machine-<yyyy-mm-dd>.jsonl`. Its rates cover the whole minute since the
tick before, whose counters are kept in `<BRAIN_HOME>/cache/sample-tick.json`; after a reboot, a sleep or a gap of more
than 15 minutes one line has no rate. Instead of process rows it counts every process once under its **owner**: an agent's
session, a pytest run, an MCP server, a brain command by its name, Docker, the programs on top by image name, and the rest
summed. No command line is written. The day's first tick adds the Brain's sizes (each project's graph, records and
worktrees, the ledger, the engine's venvs), gzips the days before yesterday (`machine-<yyyy-mm-dd>.jsonl.gz`, which
`--read` opens too) and turns the days beyond the last 30 that have samples into hourly aggregates
(`machine-hours-<yyyy-mm>.jsonl`: p50, p95, max, the top owners), kept for good. The days are counted, never dated against
the clock: one that jumps ahead drops nothing more than a normal day does. One tick runs at a time. A tick takes about 0.4 s of CPU
time, its start included: under 1 % of a core. A busy day takes 3 to 4 MB, about 0.3 MB once gzipped. `brain alerts` warns (`sampler:silent`) when an installed sampler has not
ticked for 15 minutes of awake time.

### Projects the brain only reads, projects that share a root

An entry `access: read` in `projects.yaml` is a project the brain reads and never writes (its own sessions do): it
holds `title` and `access` only, no command loads or names it (`--project` refuses it), no guard reaches into it, and
`brain projects`, `brain status --all` and `brain check --all` count it. Only `read` is read only: any other value
than `read` or `write` is invalid, named as such by `brain check --all`, `--project` and the rules' scopes and packs,
and the entry is never loaded (it needs brain 0.3.0 or later on every machine: an older brain loads it as a full
project). Several projects may share a root (a hosted project aside: « Hosted projects »): the first
registered owns it (its records, its decision queue, its rendered files, its repo for `brain audit`), and each next
one declares its own store, journal and decision log (the defaults are the owner's: until it does, it is not loaded,
and `brain check --all` says what to declare). A first entry the brain skips for its `access` value (a typo, or
`access: read` with a `root:` still there) keeps owning its root, so the next one never takes it over; a hosted entry
the brain skips never does, since it writes nothing there. A sharer's board and roadmap sit beside its store
(`prog/graph` writes `prog/kanban_graph.md`), as do those of a project's second store. At such a root, `brain sync`, `check` and `refresh`
cover every project registered there, and `--store prog/graph` runs as the project that lists that store.
`examples/projects.yaml` has both.

### Hosted projects: a backlog in another project's store

A project whose items live in another project's store declares it (`brain.hosted`), instead of a store of its own:

```yaml
kiosk:
  root: ../kiosk
  backlog: {in: my-project, where: {any: [{repo: kiosk}, {module: K1}]}}
```

- `in` names the host, a registered project (an id or an alias), or `<project>:<store>` for one of its stores
  (relative to its root). A host may be hosted itself: the scope is resolved up the chain at any depth, every level's
  filter holding, so a sub-project of a hosted project plans the slice of its slice; a chain that comes back on itself
  is refused.
- `where` is the filter, a clause of one key (grammar 1): `{repo: NAME}` (an item whose `props.repo` or `props.repos`
  names it), `{module: ID}` (`props.module`), each a name or a list of names, `{any: [...]}` and `{all: [...]}`. A prop
  may hold several values, comma-separated or as a list; each is compared whole and without case, never as a
  substring (`module: K1` does not take `K10`).
- The grammar narrows: a clause this engine does not know is a note of `brain check --all` in read mode (an error in
  strict mode, as in CI) and refuses the project wherever it is resolved, since skipping a clause would widen or narrow
  the slice in silence. A later engine's clause lands in a registry once every machine runs that engine; an engine
  before this key notes the key and plans nothing for the project, as before.
- A hosted project declares no `stores:` (`brain check --all` refuses both) and has a root of its own: at a root
  another project is registered at (one skipped for its `access` value included), it is not loaded, whichever entry
  comes first, nor is any other hosted entry there (none of them owns that root, so the project that does is never
  refused for them; `brain check --all` names each one), since its store there would be the other's.
- `brain check --all` also resolves each host chain: a host that is not a loaded project, or a chain that comes back
  on itself, is an error there (a host store missing on the machine that checks is left to the planner's refusal).

`brain wave plan`, `brain wave propose`, `brain wave placements` and `brain next` read a project through this scope:
its own store, or its host's store with its filter (a filtered `brain.waves.Plan`: the cutter, the ranking and the
placements unchanged; a prerequisite outside the slice is still read, never planned), its host's records, claims and
`config.json`, its own repos then its hosts'. The host's lifecycle types the slice's items, as its `close-merged` reads
them: a merged item of a life host stays open to its owner. The other way round, `brain wave plan`, `brain wave
propose`, `brain next` (`--all` too), `brain wave close-merged` and `brain collisions` on a store read the repos of every project it hosts, at any
depth (`brain.hosted.guests`): what merged there closes the store's items, its additive files count hot, and its
branches are crossed with them. A hosted project's repo whose name another repo read holds is left out and said, since
`<repo> #N` must name one: give it a `name:`. `brain wave retro` still reads the project's own repos. A project of the chain whose repos cannot be
resolved (a bad `repos:` entry, a production checkout on another drive) is said, and what merged in its repos alone
counts open. The host's items stay the context: a slice item placed after or with a
host item keeps that placement, and `propose` drafts a slice item that depends on a host item the host placed in a
wave after that wave. A backlog that cannot be resolved (a bad entry, a host not loaded, a cycle, a chain that ends
at no store) is refused, exit 2, with why; a project without a backlog reads its own store as before. `--store PATH`
reads that store in place of the scope's, the project's filter kept. `brain next` on a hosted slice says the scope in
its first line (`--json`: `scope`, and `host`), points at the host for its waves (`brain --project <host> next`), and
shows the lots of the slice's open items in no wave (as `brain wave plan --open` cuts them, its merges read the same
way) when the host's current wave holds none of them; its priority lane and its review debts are the slice's alone.
The host's waves stay the host's: `brain wave add`, `close`, `check`, `close-merged`, `rename`, `import` and `retro`,
which act on whole waves, refuse a hosted project (exit 2) and name the last host of its chain; its own waves come
later. Every other command still reads a project's own stores.

### Project ids: aliases, labels, tombstones

A project's key in `projects.yaml` is its **id**, frozen at birth (`brain.projectids`): records, ledgers,
`BRAIN_HOME` files and `--project` lines name it for ever, so a rename changes its `title` (the one line saying what
it is) or its `label` (a short display name), never the key. The names it had go to `aliases`, which `--project`,
a scope reference (`--scope`, a path of ids), a plugged project's verb (`brain <alias> ...`) and `brain docgraph pin`
resolve to the id with a notice on stderr; `$BRAIN_PROJECT` resolves one silently, so the timing events are keyed by
the id. A project that ends (merged,
split, turned into a process, retired) keeps its entry as a **tombstone**, `status: merged | split | became-process |
archived`, holding `title`, `label`, `status`, `aliases`, `parent`, `classes`, `access`, `lineage` and `repos` (read
for their names only) only: no command loads it, `brain projects` lists it with its fate, and its id and aliases are
never taken again.

```yaml
orchard: {root: ../orchard, title: the orchard's planner, label: Orchard, aliases: [old-orchard]}
old-lab: {title: a lab merged into orchard, status: merged, aliases: [lab], parent: orchard,
          repos: [{path: ../lab-code, name: lab-code}],
          lineage: [{merged_into: orchard, at: 2026-12-03, adr: adr-2026-12-03-lab-merged}]}
seeds: {root: ../seeds, lineage: [{split_from: orchard, at: 2026-12-04}]}
```

**Lineage** (`wi-brain-project-lineage`) says where a project went, a list of events appended, never rewritten, each
one kind with its date `at` and its decision `adr`: `merged_into: <id>` (with `status: merged`), `split_into: [<id>,
...]` (on the original: `active` when it keeps its id, else `status: split`), `split_from: <id>` (on the new
project), `became: <a process, a procedure or a schedule>` (with `status: became-process`). Targets are registry
ids, never aliases. `--project` on a merged tombstone runs as the project it was merged into (a chain followed), with
a notice; a split, became-process or archived one is refused, its fate said. `brain check --all` refuses an event of
the wrong shape, an unknown target, a kind its status contradicts and a merge chain that loops; it warns when a
tombstone merged, split or became-process says no lineage, and when a split's two sides disagree. A single mapping in
place of the list, an unknown kind or key are notes (strict, CI: errors), so a later minor may add kinds.

**Project nodes.** A store whose schema declares the type `Project` (the brain's own, the first of its stores that
does) gets from `brain sync` one node per registry entry and scope-tree container, `project-<id>`, in
`nodes/_generated_projects.yaml` and `edges/_generated_projects.yaml` (`brain.projectnodes`): status `active`, a
container's `archived` or a tombstone's own, props `kind`, `label`, `aliases`, `fate`; edges `part_of` (its parent),
`spans` (the store's Repo nodes of its repos), `merged_into`, `split_from` (from either side of a split), `became`
(when the store holds that node; else a prop) and `decided_by` (each event's ADR the store holds), each only when the
schema declares its type. A doc, an item or an ADR then links to `project-<id>`, and `brain item show project-<id>`
says where it went; `brain check` says when the files are stale. To opt in, the schema adds the type `Project`, the
statuses `merged`, `split` and `became-process`, and the edge types `spans`, `merged_into`, `split_from` and `became`.

**Setting nodes.** A store whose schema declares the type `Setting` (the settings layer v1: `brain init`'s, or
`research_graph layers add settings --write`) gets from `brain sync` one node per key of the brain's
`config.json` and `permissions.yaml`, `cfg:<project>:<file>:<dotted.path>`, in `nodes/_generated_settings.yaml` and
`edges/_generated_settings.yaml` (`brain.settingnodes`): props `key`, `file`, `source` (the file, else `default`),
`value`; edges `decided_by` the ADRs of the change that last set the key (from git: the ADR headings that PR
appended). A premise names them (`brain decision premise add ADR --rests-on cfg:...`), `brain impact --diff` lists the
ones a change sets, and a key a config migration renames keeps its edges (docs/premises.md, docs/formats.md).

Ids and aliases are one namespace across the registry and `scopes.yaml` (a container takes `aliases` too):
`brain check --all` refuses an alias that is another node's id or alias, its own id, not kebab-case from a letter (2
to 40 characters), or `global`, and a tombstone that still holds a live key (a root, a store, a production checkout:
its guards stay on while it is red); a status it does not know is a note (strict, CI: an error), and the entry is not
loaded either. An id that is not kebab-case is a warning only: it stays as it is, and `brain project add` mints
kebab-case ones only, never a registered name or a container's id; under config.json `projects.ids_strict: true`
(optional, off by default: the refusals 0.6.0 adds) also 2 to 40 characters only, never a name another node holds
as an alias (off, such a name is still refused when it would add an error to `brain check --all`). An alias two nodes declare resolves to neither. A
private project's aliases and label are as private as its id: they join the deny terms the registry derives
(`public.derive` `projects`) and those of the tree (`public.deny_from_tree`), and so do a tombstone's names; an entry
the walk skips (a status or an access typo, a tombstone that still names its repos) keeps its repos' names there,
so a typo never shrinks the list. A tombstone keeps the `repos:` it held for that: their names (a repo's `name:`,
else its path's folder) stay in both deny feeds, never resolved on disk and never a path a guard protects. A store's `project:` in `config.json` that names an alias
keeps its project's class floor and vault recipients. A repo's
`name:` is its frozen id too: `brain check --all` warns when a project's repo has no `name:` (it is named after its
folder) while the project's graph names a repo no registered one answers to (`code:`, `doc:`, `test:` ids), the sign
of a clone in another folder. A node id's slug (`wi-<slug>-...`) says where it was born, never where it lives: no
command reads a project from an id. The keys need brain 0.6.0 on every machine: an older brain notes them as unknown
(CI refuses them) and reads a tombstone as a project at the registry's folder. `lineage`, and `repos` on a tombstone,
need the release that brings them on every machine: an older brain notes `lineage` on a live entry (CI refuses it)
and refuses both on a tombstone as live keys.

### Node aliases: a graph node's other names

The same doctrine on a store's nodes (wi-brain-node-aliases; research_graph's `aliases`): a node's id is frozen once
written (`brain item set ID id=...` is refused), and a name it had or that people type becomes an alias,
`props.aliases`, on a node of any type. `brain item alias add ID NAME...` writes them, refusing a name another node of
the store answers to (its id or an alias, case and separators folded: `Wave_0.3.4` is `wave-0-3-4`); `brain item alias
rm ID NAME` takes one away only once nothing names it: another node's title or prop, an edge, a DDR's links (it lists
them; write the id there first). Every `brain item` command, `brain adr show` and `brain spec show` given a node, and
research_graph's node queries (`item`, `decisions`, `impact`, `milestone`, `code`, `provenance`), read an alias as its
node's id with a note on stderr; two nodes answering to one name resolve to neither. An edge names the id: the loader
refuses an edge to an alias and says which id to write, so a store stays readable by an engine before the aliases.
`brain check` refuses an alias that folds to its own id, another node's id or another alias (docs/formats.md, « Node
aliases »). One store at a time: an alias is never resolved in another store.

```yaml
- {id: wi-graph-export, type: WorkItem, status: todo, title: "...", props: {aliases: [wi-export-graph]}}
```

### The notes home: `brain notes`

The owner's notes live beside the work brain, in a private repo of their own: Markdown with wikilinks, one idea per
note (`brain.knowledge`). Any editor works; Obsidian opens the folder as a vault and is never required. The brain
finds the home through `config.json` `knowledge.path` (relative to the file's folder), else the first `projects.yaml`
entry with `kind: knowledge` (`title`, `kind`, `root`, `parent` and `classes` only: it is never loaded as a project,
`--project` refuses it, `brain check --all` checks it), else `--dir`. Both need brain 0.5.1 or later on every machine:
an older brain notes the config key as unknown (CI refuses it) and loads the entry as a project.

The folders say the lifecycle and the class, never the subject; a note's `scope` (ids of the scope tree), `type` and
`tags` are properties of its front matter (`schemas/notes.schema.json`):

| Folder | Class | In git |
|---|---|---|
| `inbox/` | private | yes: captures; an agent only proposes a note here, by PR |
| `notes/`, `sources/`, `maps/`, `templates/`, `attachments/` | private | yes |
| `daily/`, `people/` | confidential | no: on the owner's devices; a person's contact data belongs in `people/` alone |
| `sealed/` | sealed | no, and never indexed |
| `_brain/`, `_maps/` | generated | no |

`config.json` `knowledge.folders` raises a folder's class (never lowers it; a folder of the owner's own named there
joins with its class, and one above private is kept out of git like `daily/`); a note's `class` raises its own, for
`check` and `find` alike.

- `brain notes init DIR [--from VAULT] [--apply] [--json]` prints the plan: the folders, one template per note type,
  the `.gitignore` of the folders git must never hold, a README and the agents' rules. `--apply` writes it, each file
  through a temporary name, never over a file that is there; a `.gitignore` already there keeps its lines and gets the
  missing ones appended (a new repo's own one included). A file where the layout puts a folder is refused. `--from`
  copies an existing vault's notes into `inbox/` and its other files into `attachments/` (never `.obsidian/`, `.git/`,
  `.trash/`, `_brain/` or `_maps/`); a vault's top folder that the layout names (`daily/`, `people/`, `notes/`...)
  keeps its place, and so its class: a copy, the vault is left as it was. Creating the repo and choosing its
  visibility stay the owner's.
- `brain notes check [--dir DIR] [--json]`: each note's front matter against the schema (an editor's own key is a
  warning; a date written unquoted and a byte order mark are read), an id used twice, a cited Brain id (`links`, or a
  `[[wi-...]]` wikilink) the registered graphs do not hold, a secret pattern (named by its line, never printed), an
  e-mail address or a phone number outside `people/`, a `share` on a note above private, a class under its folder's,
  tags that differ only by case, a line missing from the `.gitignore` and a file git tracks in a folder it must never
  hold. A value of the wrong shape is reported, never a crash. Exit 1 on an error.
- `brain notes find WORDS... [--confidential] [--scope ID] [--limit N] [--dir DIR] [--json]`: the notes that hold
  every word, best first, by SQLite FTS5 (a plain LIKE search where SQLite lacks it), zero token. Private notes only
  unless `--confidential`; a sealed note, by its folder or its own `class`, is never indexed. The index is
  `$BRAIN_HOME/notes-index` (derived, rebuilt when a note or a folder's class changes).

The owner commits their own edits (the Obsidian Git plugin, or git); a scheduled commit would be a new scheduled task,
the owner's to decide. Later items add the setup wizard's step, `brain notes sync` and the Obsidian and Notion
adapters.

### The scope tree

Projects can sit in a tree (`brain.scopes`): Global at the root, the brain itself; containers (a sphere, an
organisation, a unit, a folder) and projects under it, projects inside projects, one parent each. A project's place is
the `parent:` key of its entry in `projects.yaml` (a read-only project and a tenant mount take it too); the containers
are declared once in `scopes.yaml`, beside `config.json` (config.json `scopes` names another file, `$BRAIN_SCOPES`
another path):

```yaml
v: 1
scopes:
  pro:     {type: sphere, title: Professional}
  acme:    {type: company, title: ACME SA, parent: pro, classes: {floor: confidential}}
  finance: {type: unit, title: Finance, parent: acme, also_under: [ops]}   # also_under: a shortcut, display only
```

A container has a `type`, and `title`, `parent` (default global) and `status` (`active` or `archived`); `classes:
{floor}` is read by `brain classes` and `brain vault`. Types are ids with labels (sphere, company, institution,
government, association, unit, office, team, folder, project, tenant); `config.json` `scope_types` renames one
(`{"unit": {"en": "Department"}}`, the id kept), adds one, and may say which `children` a type accepts. `brain check
--all` (and a brain's own root) refuses an unknown parent, a cycle, an id used by a project and a container, an unknown
type or one its parent does not accept, a class floor under an ancestor's (a guard only tightens), and a tree that
`config.json` or `BRAIN_SCOPES` names and that is missing; it notes, and refuses in strict mode, what would read as no
floor (a key written twice, in `projects.yaml` and `config.json` too, an empty `classes:`, a floor indented under another
key) and a registered store that holds nodes and no `schema.yaml`, which nothing checks; it warns past six
levels. `brain scopes [--scope REF] [--depth N] [--archived] [--lang fr] [--types] [--json]` prints the tree with the
projects under each node; with `--json`, each node carries its class floor (wi-brain-scopes-json-floor): `floor`, its
own `classes.floor` as declared (`null` without one), and `floor_effective` and `floor_from`, the strictest floor along
its chain, itself included, and the node that sets it (what `brain classes` resolves; `null` without one), and the
document's `classes` lists the classes weakest first, so that a reader folds a container at or above a class without
retyping their order. A floor that is no class (`brain check` refuses it) is given as written in `floor` and left out of
`floor_effective`: a reader that fails closed ranks it above every class. The keys are additive only
(`tests/test_scopes.py`). `brain sync` writes `notes/scopes_graph.md` (generated, never edited). `brain status
--scope REF` shows the projects of a node's subtree, with the totals when it holds several, and so do `brain resume`,
`digest`, `queue`, `tui`, `usage`, `cost`, `audit` and `permissions` (with `--requests`, `permissions --scope` keeps its
older meaning, a level's start): REF is an id, a path of ids (`pro/acme`), `global` (as `--all`), `.` (the project of the folder) or `..` (its parent); `--project` and `--all`
stay. Without `scopes.yaml` and `parent:`, every project sits under Global and nothing changes. An older engine
reads `parent:` and `scope_types` as unknown keys (a note; refused in strict mode, CI) and refuses `parent:` on a
read-only entry or a mount: add them once every machine and the brain repo's CI run the release that knows them.

**What a node hands down.** `brain scope explain [KEY] [--scope REF] [--json]` (`brain.inherit`) says what a setting is
worth on a node and what each level asked: the engine's default, the brain's own file (`config.json`, or
`permissions.yaml` for the never-grantable categories), each ancestor from the root down, then the project's own entry.
Each setting combines by its nature, declared once in `inherit.KEYS`: a guard only tightens (`usage.sessions`,
`automation.levels.*`, `never`, `classes.floor`), a preference takes the nearest value (`notify.quiet_hours`,
`brief.classes.*.model`), a list adds up. A level that was not followed says why. Without a KEY it lists every setting
that has a value, but for the defaults the engine sets one by one (`automation.levels`, `brief.classes`,
`brief.agent_models`: ask for them by that name). Today the class floor, the facets and the usage caps follow the tree;
the explanation says which levels this engine passes over. Only the names of `notify.channels` are shared, a project
being free to route to a channel another one declares.

**A cap for a whole group.** From `v: 2` of `scopes.yaml` on, a container may hold `usage: {sessions, brainstorms, warn,
critical}`, and every project under it takes it, as does what sits under a project that holds one:

```yaml
v: 2
scopes:
  acme: {type: company, title: ACME SA, usage: {sessions: 4}}
```

A lower level only lowers it; `brain check --all` warns of a value that changes nothing. The cap is « no new session below
this node while 4 run on this machine », not « 4 sessions for this company ». A file or a value that cannot be read, a
registry that is missing or empty, a chain that stops before the root: the last caps read hold, and `brain usage guard`
says so and since when. What can be read counts as written, looser included. To write the first one: update every machine, set config.json
`engine.min` to the release that reads it, then move the file to `v: 2`; `brain check` refuses the setting before that. An
older engine refuses `v: 2` in its check and its hooks pass over the cap. A project's own `usage` needs the same `engine.min` once it holds `warn` or `critical`, or reaches a project under it at
`v: 2`. To go back, remove the settings and write `v: 1`.
Other settings are refused on a container until an engine applies them. The caps and the rest of
`usage.guard` are the personal brain's in every project, one that holds a `config.json` of its own included; a file
`$BRAIN_CONFIG` names beside it may lower the four caps and changes nothing else of the guard.

**A project's perimeter and distribution.** A project's entry in `projects.yaml` (a read-only one too) may say whom
it mainly serves, `perimeter`, among the perimeters of a life and of organisations: `life`, `career`, `enterprise`,
`institution`, `gov` or `foundation` (what serves every perimeter: the brain itself, a shared brick); and who uses it,
`distribution`: `own` or `distributed` (a product used by others).
A container of `scopes.yaml` may carry either as the default of its subtree: a project without its own value carries
the nearest one along its chain (a container's default, or a parent project's own value), its own value winning;
visibility stays derived from the licence and the repos, the class floor from the tree. `brain check --all` refuses a
value that is not a word and names one it does not know (a note; strict, CI: an error), which readers keep as written
(a later engine's value); a missing one is allowed. `brain projects --json` and `brain scopes --json` carry, for each
entry or node, `perimeter` (its own, `null` without one), `perimeter_effective` and `perimeter_from` (the value it
carries and the node that sets it, `null` without one), and the same three keys for `distribution`; `brain projects`
prints them with where an inherited one comes from. `brain projects --perimeter P` keeps the entries whose perimeter,
own or inherited, is P (a value of the list, or one the registry carries; a typo is refused, and so is `--perimeter`
with `--keys`, `--absent` or `clone`, which list no entry).

A container's `lifecycle.typologies` (spec-brain-product-lifecycle LC-1; the rest of the key waits on
`wi-brain-lifecycle-stage`) names ids of the typology catalog: `brain typologies [--lang fr] [--json]` lists its
entries (each with its column to the Vision's modules, J1 to K4) and their sub-profiles, the lifecycle's stages and the
standards' stages mapped to them; `brain typologies show ID [--stage S]` shows one id and the graph layers a project of
that kind is proposed at a stage. `config.json` `typologies` renames labels (`{"software": {"fr": "Produit
logiciel"}}`) and adds a brain's own ids (`{"podcast": {"en": "Podcast", "parent": "creation"}}`); an id the catalog
does not know is a note in read mode, an error in strict mode (CI) ([docs/typologies.md](docs/typologies.md)).
The typology packs bundle what a kind adds to the core (its layers, standards, gates by stage, clauses of done, one-way
doors, roles, guards, registry keys): the engine ships `software`, `research` and `hardware-cad`, a brain takes one in
`source/packs.yaml` with `from: engine`; `brain typologies packs` lists them and `brain typologies propose PROJECT
[--apply]` plans what a project's typologies propose, never turned on silently
([docs/typologies.md](docs/typologies.md#typology-packs)).

**The workspace.** What a session of a project gets is computed, never written (`brain.workspace`): `brain workspace
explain [--project P] [--item I] [--agent A] [--machine M] [--refresh] [--json]` prints, at zero token, its
typologies (an item's `props.typology` narrows the node's `lifecycle.typologies`), its stage (none declared reads as
`build`), its profile, the active packs of `source/packs.yaml` (the core, the packs for every project, those naming
it, and a typology pack only when its typologies meet the workspace's) and their rules, guards, procedures, MCP servers
and gates at the stage, its standards, its definition of done, its data class floor, its folder, machine and agent,
each with where it came from. This first cut reads the node's own axes; the ancestors' merge along the scope tree
comes later. A folder outside the registry resolves to today's session (the core, stage build). The result is cached
in `<BRAIN_HOME>/cache/workspace/<project>[--<item>].json` with the hash of its inputs, rebuilt when one changes; its
`workspace/v1` document is a public contract ([docs/typologies.md](docs/typologies.md#the-workspace),
[docs/formats.md](docs/formats.md#the-workspace-document)). At session start and subagent start, the `workspace.sh`
hook injects one banner line and only the active packs' rule deltas (the core's stay `inject-rules.sh`'s), each pack's
within 40 lines, which `brain lint rules` counts; nothing outside a registered project.

**The deny list from the tree.** With `config.json` `public.deny_from_tree: true`, `public.deny.repos` gains, after the
hand list, the name of every project whose class floor along its chain is `private` or stricter (a container's
`classes: {floor: private}` covers its whole subtree, sub-projects, read-only projects and mounts included; a
project marked on its own entry, `classes: {floor: private}` in `projects.yaml`, read-only entries and mounts too,
counts as well, and its floor also binds its stores in `brain classes`) and the
names of its repos (`brain audit`'s, and their folders), a repo of `public.repos` left out: a private project placed in
the tree is denied by `brain check --public` and the public guard without a hand edit, and the hand list keeps the
people, users, hosts and paths. `brain scopes --deny` prints the generated terms. With it on, a `scopes.yaml` or a
registry that cannot be read, a tree file named but missing, no tree at all, or an error of the tree's check (an
unknown parent, a floor that is no class) makes the public and secrets guards refuse: the list would miss terms. A
term is a whole word matched without case: a private project or repo named after a common word (`data`) would block
the engine's own text, so rename it, or keep it out of a private subtree. Off by default. An older engine reads the key
as unknown and generates nothing: keep the repos in the hand list until every machine and the brain repo's CI run the
release that knows it.

**The deny terms derived from the registries** (`wi-brain-public-deny-derived`, brain.denylist). Whatever the scope
tree, `brain check --public`, the commit and push guards and `brain boundary`'s readiness also refuse the names the
brain's own registries declare, from the day they are declared: `hosts` (the machines of `config.json` `hosts` and
their `aliases`), `people` (`identity.owner`, `identity.display_name`, `members.yaml`'s people), `projects` (the
registry's projects, read-only ones too, and their repos by name and folder), `specs` (the file names under
`docs/specs`) and `modules` (the module registries' names, and ids of 4 characters or more: a short code such as `D7`
names nothing). Each joins its category after the hand list. `config.json` `public.derive` picks the sources (a list;
absent, all of them; `[]`, none); `public.public_names` (`{name: reason}`) keeps a public name of a registry out (a
third-party tool a project reads, an engine capability a module is named after); the engine's own names (`brain`,
`research-graph`), the names of `public.repos`'s owners and repos, and a name shorter than 3 characters are never
derived, in any spelling; a project rooted at the brain's own folder (or at the top of a worktree or the main checkout of the same repo) gives its repos, not its name; one in a subfolder keeps its name derived. `brain check --all` (and a brain's own
root) warns about each declared name no deny list holds in every spelling, when `public.derive` leaves its source
out. A term, by hand or derived, matches in every spelling of its separators: `acme-lab` also refuses `acme_lab`,
`Acme Lab`, `acme - lab` and `acmelab` (a Python module named after a hyphenated repo). A new spec, machine or module changes the rules the stamps are keyed
by: rerun `brain check --public --history` before the next push. A registry that cannot be read (a YAML error, a
conflict marker in `projects.yaml`, `members.yaml` or a module registry) never yields a shorter list: the public and
secrets guards refuse, as for a configuration they cannot trust, and `brain check --public` stops (exit code 2).

**The deny list for another scanner** (`wi-brain-deny-gitleaks-render`, brain.denyrender). `brain public deny render
--format gitleaks` renders the same terms (`public.deny`, the scope tree's, the derived ones) as a gitleaks
configuration, so that a repo's private-name scan reads one source instead of a second, hand-kept list: one rule per
category, `brain-private-<category>`, each term matched as `brain check --public` matches it (case aside, `/` and
`\` alike, its separators in every spelling, whole words), written for Go's regexp engine, its longest part as the
rule's keyword (none when a term is not ASCII). The file stands alone: gitleaks' default configuration allows lock
files, images, vendored folders, `true`, `false`, `null` and system paths, which would hide some terms, so a repo runs
it as a pass of its own (`gitleaks dir . --config <that file>`) beside its usual scan; `--extend PATH` extends a
configuration instead (made absolute), whose global allowlists then apply to these rules. The plan prints the file, the rules and the term counts, never a term; `--apply` writes it only
when it changed, atomically, mode 600 on POSIX (on Windows its folder's ACL: the owner's profile), and never inside a
git repository (default
`$XDG_CONFIG_HOME/brain/gitleaks-private-patterns.toml`, `~/.config/brain/...`; `--out` another); `--json` gives the
plan. The owner updates a CI secret from the file themselves. A registry that cannot be read renders nothing (exit 2).

**The personal graph's ids** (`wi-brain-public-private-ids`, brain.privateids). When `config.json` names a public
repo, `brain check --public` and the public commit guard also refuse, as the `graph` check, what the registry's stores
hold of the owner's graph: an ADR's or a DDR's id (the owner's decisions and answers) whatever its project; any other
id of the shapes `wi-`, `adr-`, `feat-`, `ddr-`, `spec-` and `les-` of a project that is not the public repo's own (the
projects with a repo named as the public repo, whose items, features, specs and lessons the engine cites on purpose:
its CHANGELOG, its docstrings, FEATURES.md); and an ADR's title of 4 words or more, matched on its first 8 words
whatever the case and the punctuation (a title quoted whole, or cut where a view truncates it). An id no store holds
passes (a test's invented `adr-2026-01-01-x`), as does a file under `public.allow`. A store that does not load is said
in the check's notes, its ids unchecked. The PR's title and body are read too, against the ADRs not merged or not
pulled here as well, by this check and by `brain merge-ready` (`wi-brain-public-check-pr-text-graph`): a `Contract:`
line may name its ADR's id, never its title. The ids are not part of the stamp's key: a new item every few minutes would
void every stamp, and a line checked before an id existed cannot hold it.

**A node of the private scope tree** (`wi-brain-public-scope-tree-copy`, brain.privatetree). The same `graph` check
refuses a line that copies a node of `scopes.yaml` or `projects.yaml`: its id with its own title, parent or class
floor, written as data on one line in any order, or as a YAML block. An id alone, often a common word, passes, as do
the engine's default spheres, a public name and a line that carries `public-check:allow`. A fixture invents its tree.

**A line published already** (`wi-brain-public-check-published-history`). In an append-only file (a journal, a decision
log, a graph's nodes and edges) a denied term passes on a line that the remote's default branch holds word for word: a
new line that names it is still refused, and a note counts those that pass. A finding whose file has its
`public.allow` entry in another worktree of the brain, or merged there and not pulled, gets a note that says so
(`wi-brain-public-allow-order`): merge that PR first.

**A private name that is a common word** (`wi-brain-private-name-common-word-warn`, brain.publishednames). `brain
project add` and `brain check --all` warn when a project's name, alias or repo is a word of the engine (a typology, a
template), or stands already in a public repo that is on this machine, with the count and the first places: it is a
denied term from the day the entry merges. Rename the project, or name it under `public.public_names`.

**The changelog fragments against the records' ADRs** (`wi-brain-fragment-adr-title-lint`, brain.fragmenttitles). A
fragment (`packages/brain/changes/<item>.md`) tends to restate its item's decision, and so its ADR's title; written in
a records worktree, that ADR reaches the store only once the records PR merges, after the engine PR, and engine main
then fails the check above. So a fragment's lines are also matched, with the same matcher, against the ADRs of the
registered projects' decision logs in every worktree of their repos that the store does not hold yet: `brain check
--public` refuses such a line as `graph` (`... (not in the store yet: written in <worktree>)`), in the tree and,
with `--history`, in the branch's commits, so the push guard refuses the engine PR's push; `python packages/brain/installer/changelog.py check` (and `release_check.py`) refuses a
fragment line that repeats an ADR of the store or of a worktree, naming the ADR and asking for a rewording (and any
other id the check above refuses). A scientific decision log is not read (the check refuses no SDR), nor the logs of
a project with a store pushed with the public repo; a fragment under `public.allow` is read by neither check. With no
records store reachable (no `config.json`, no public repo named, the brain package not installed: a stranger's clone,
CI's `release-check` job) it checks nothing and says so in a note; an installed engine older than the check is named
in the note (`the installed engine predates the check (brain X.Y.Z)`), the check being off there until it is
installed.

**The secret scan, hardened** (`wi-brain-secretscan-hardening`, brain.secretscan), before the first machine snapshot.
A PEM private key matches as a whole block, from its `BEGIN` line to its `END` line (to the text's end when it has
none): a ledger's line drop takes the key's body too. The fleet's token formats are known: ntfy (`tk_`), Tailscale
(`tskey-`), GitLab (`glpat-`), PyPI (`pypi-`) and npm (`npm_`). A unit (a note, a rules file, a snapshot's unit) is
refused whole on a match (`secretscan.clean_unit`), never sent with its matching lines dropped. `gitleaks:allow` waives
nothing under `machines/` and `memory/`, the folders committed in clear: the commit guard reads them with the built-in
scan even when gitleaks (which honours the mark) is on the PATH, and `brain check --public` refuses there too.
Elsewhere, a commit and a public push let the name of a secret pass when two things agree: the key ends as a name's
does (`token_file`, `secret-name`, `key_env`, `secretKeyRef`: file, path, env, var, name or ref, after a separator or
a capital) and the value is words of letters and short numbers in one case (`hub-notes-vapid`, `LAB_API_TOKEN_2`). A
bare `secret:` stays refused whatever its value: a signing key can be words. A
blocking decision about the owner's rules or notes (`brain decision ask --rule FILE#SECTION --note PATH`, stored as
`links.rules` and `links.notes`) is notified as a pointer only, « A blocking decision waits for you »: never its
question, options, a rule's text, its id, its project or the host. When it cannot leave at once it waits as any other
message does, in the outbox or for the end of a quiet; the project that asked is kept beside it on this machine, to
send it through that project's routes, and is never sent.

**The private text before a tag.** `brain check --public --private-text` also compares the tracked files with the
personal brain's own text, its rules (`config.json` `rules`) and its notes (the Markdown under `memory`), by windows of
8 words, lowercased, so case, punctuation and line breaks hide nothing: a sentence copied from a rule or a note is a
`text` finding (the file, its line, the source), even when it names no denied term. A file under `public.allow` is not
read. A passage that the repo's last release holds already passes, and the note counts and places it: public since then,
it is a note that quotes the repo (`wi-brain-private-text-engine-quotes`); one that no release holds is refused, a
quote or not. It runs before each tag (docs/release.md, « 3. The tag »), never stamps, and its findings are not part of the
push guard's stamp. The push guard runs the same comparison as advice on each push to a public repo that it lets
through (wi-brain-private-text-prepush): the lines the push's commits add that the remote has not, compared with this
machine's rules and notes, each passage named by file, line and source (never its text) in the session's context, so
it is reworded in its PR rather than before the tag; nothing is refused, and a scan that fails lets the push go.

**The commits the public check reads** (`wi-brain-public-stamp-says-its-range`). `brain check --public --history` reads
every commit of HEAD beyond the remote's default branch as last fetched, those already pushed on the branch included
(the whole history before a first push), and its stamp says that range. So a finding in a commit pushed earlier refuses
the branch's next push too: a commit on top never clears it, the branch is made again without it. Two clones give no
range, so nothing is stamped and the check exits 1. A shallow one, whose history is cut: `git fetch --unshallow`. One
where the remote's default branch is unknown (a clone or a fetch of one branch): `git remote set-branches --add origin
<default branch> && git fetch origin` (`git ls-remote --symref origin HEAD` says its name), then, when it is not
`main`, `git remote set-head origin --auto`. A name the remote does not have makes each later fetch fail: `git remote
set-branches origin <the branches you want>`, without `--add`, writes the list again. After the remote renames its default branch, `origin/HEAD` still names the old
one, so the check reads more commits than the branch's own, never fewer: `git fetch --prune origin && git remote
set-head origin --auto`.

**The text of a private repo, and every machine's name** (`wi-brain-public-check-host-and-private-text`,
brain.privatecopy). `brain check --public --history` also compares what those commits add, their messages and the
title and body of the branch's open PR (read by gh; `--pr-body FILE` reads them before the PR is opened) with the
private repos of the registry that are on this machine, and refuses, as a `copied` finding, 8 words or more of one of
their commit subjects and 12 or more of one of their documents (docs/guards.md, « Text copied from a private repo »).
A public repo made from a public template names that template in `config.json` `public.published_from`: what its default
branch already holds is no copy.
The finding names the place and the repo, never the text. `brain merge-ready` reads a PR's text the same way. The
derived `hosts` also hold each machine another registry names before `config.json` `hosts` declares it: the message
keys' (`coordination.stream.keys`), a probe's, a schedule's, `members.yaml`'s keys', `permissions.yaml`'s, the memory
sync's branches', and this machine's own name.

**One privacy scrub** (`wi-brain-privacy-scrub`, brain.scrub) for what leaves the machine, beside the secret scan's
line drop: a line of `ledger/errors.log` (a crash report included), a notification's title, text and link, and what
the outbox keeps to send later (its free text: body, title, link, message, reason; never what routes it, a project, a
key, a level or a channel). It replaces a secret's match by `<secret>` (URL credentials keep their scheme and host; a
password after its word, quoted or in JSON), an e-mail address by `<email>` (a no-reply or example one is kept), the
user's own home folder (whole, a name with a space included) and any home folder with its user name
(`C:\Users\name`, `/Users/name`, `/home/name`, WSL's `/mnt/c/Users/name`, a share's `c$\Users\name`) by `~` with the
rest of the path kept, this machine's and the fleet's names (`$BRAIN_MACHINE`, the host name, `config.json` `hosts` and
their `aliases`, whatever the case) by `<host>`, and the login (its case kept) by `<user>`. A name of 3 characters or
fewer and a common word (`root`, `admin`, `runner`, `dev`...) are never replaced. A notification's own sending-host
field is kept, so the owner still reads where it comes from. Every pattern is linear on a long line. The corpus
`tests/fixtures/scrub/corpus.json` holds each case, its input and its expected output.

### Edges between stores

An edge of a store may name a node another store of the registry holds (every store of every registered project on
this machine; ids are unique across them): a programme's items kept in a parent project's store keep their edges to a
child's milestones, specs and decisions, and the parent's milestones group the children's. `brain item link` and
`brain item add` (`--milestone`, `--after`, `--spec`, `--adr`) accept such an id as one end, the other being the
store's own. Every brain command that runs research_graph on the store gives it the stores holding those ids
(`--foreign-store <project>:<store>=<path>`, `brain.crossstore`; nothing for a store whose edges name only its own
ids), so the store loads and its board and roadmap name the other store's node with its label
(`wi-x (parent:notes/graph)`). That holds for a project's own stores too: a store listed after its first covers no
decision log, and an edge of it to an ADR or SDR stub its first store derives (an item `decided_by` an ADR of
`notes/decisions.md`) resolves there, accepted by `brain sync` and `brain check` since 0.3.2 (0.3.0 and 0.3.1
refused it). `brain check --all` reads every edge of every store and refuses one whose end is in no
store of the registry on this machine (the store's own check refuses it too, as before), and counts the edges between
stores; a brain's own root, checking its registry without `--all`, warns of it. In a linked worktree of a registered
checkout (the one writer of the views runs in one at origin's tip), the other stores a store's edges name
(`--foreign-store`, the foreign nodes, the ids `brain item link` accepts) and the registry of modules another store
keeps are those of the worktree, at its commit, for the projects registered at that checkout or in a folder of it
(`brain.projects.seen_from`): not the main checkout's copies, which lag behind it while it is not pulled (an id only
the tip holds was an « unknown target » there, and a status changed on the tip was the main checkout's on the board).
A store the worktree lacks and the main checkout holds untracked (ignored, a repo of its own) is read in the main
checkout, under the label it has there; one the main checkout tracks is not at the worktree's commit and is not read.
The other projects' stores are read where the registry names them, and so are every store for `brain check --all` and
the registry check.

**Moving nodes to another project's store** (`wi-brain-item-move`, `brain.itemmove`). A store that held several
projects' items hands each project its own: `brain item move ID... --to PROJECT` (run for the store that holds them,
`--project` or the project at the root) moves work items, specs or milestones to the store of another registered
project (`--to-store STORE`, relative to its root, when it has several). `--prop KEY[=TEXT]` (repeatable) names
instead, or too, the work items of every status that `brain items --prop` lists. It prints a plan and writes nothing
without `--write`; `--json` gives the plan's counts and files. A node keeps its id (frozen once written, unique
across the registry) and every key, so what names it in any store, a record or a journal still names it. Its edges
follow the rule above (an edge belongs to the store of one of its ends):

| The edge | After the move |
|---|---|
| its source moves | goes with it, whatever its target |
| from a node that stays to a moved node | stays, and names the other store's node |
| from another store's node to a moved node | goes with it |
| generated (`edges/_generated_*.yaml`) | left as it is: `brain sync` writes it again from its source (counted in the plan) |

A node in its own file (`nodes/<id>.yaml`) arrives in its own file, its text and the text of its own edges file kept,
so git follows the two files; a node of a shared file arrives in the other store's `nodes/work.yaml` (in its own file
when that store keeps its work nodes so), and its edges under a dated `moved from <store>` note. Refused whole,
before anything is written: an id the store does not hold, a generated node, a node of another type, an id or an
alias the other store answers to already, a type, a status or an edge the other store's `schema.yaml` does not allow,
a project whose backlog is a slice of another's store, and a result that would not hold the same nodes and edges over
the two stores. The other store is written first: a run cut between two writes leaves a node in both stores, which
`brain check --all` refuses, and the same command resumes it (a node or an edge already there, equal, is only taken
out of the first store; one that differs is refused, both copies kept). Then `brain sync --all` and
`brain check --all` write the two stores' views and check the registry's edges. What a project's commands read by
store follows the node: `brain item show`, `set` and `close` name it with the other project's `--project` from then
on.

A CodeRef (`code:<repo>:<path>`) names a repo by its name or its checkout's folder. An active one whose repo no
project of the registry lists in its `repos:` (cloned here or not) is never measured: `brain check --all` refuses it,
a brain's own root without `--all` warns of it, and `brain audit` reports it as `coderef.dangling` (P0, ruleset 11).
A CodeRef of a repo another project registers, or of the project's own repo not cloned on this machine, stays « not
measured here » (wi-brain-audit-unregistered-coderef).

## The Brain as an MCP server

`brain mcp serve` serves the Brain to any MCP client ([`docs/mcp.md`](docs/mcp.md), `brain.mcpserver`): its rules,
procedures and decision log as resources, the procedures as prompts, and tools over the graph (`brain items`, `item
show`, `adr show`, `spec show`, `next`, `check`) and the memory (a note read, a note proposed, which the memory sync
carries by a reviewed PR). Every tool call passes the engine's guards before it runs, strictly, since other clients
run no Claude Code hook (`brain.mcpguards`), and every answer passes the secret scan. It speaks stdio (the client
launches it) or, with `--http`, Streamable HTTP on a loopback address only, each request carrying the machine's token
(`brain ipc token --init` makes it once; only `brain ipc otel-headers` prints it, for Claude Code's OTLP export).
`packages/brain/container/` defines its image (a user that is not root, the port published on 127.0.0.1 only).
Cursor gets it by a command, never a hand edit: `brain render --target cursor --home --write` merges the machine-wide
servers (those of the packs without projects) into `~/.cursor/mcp.json`, its `mcpServers` entries only, atomically,
refusing a file it cannot read ([`docs/mcp.md`](docs/mcp.md), « stdio »).
Nothing runs it on its own: a service or a remote endpoint is the owner's decision. `brain health ipc` checks every
local service the Brain starts: loopback only, the token where the service can check one (the collector's is opt-in,
config.json `ipc.require_token`, its export's header given by `brain ipc otel-headers`), no container as root
([`docs/mcp.md`](docs/mcp.md), « The Brain's other local services »). Claude Code's export settings are the brain's,
never typed by hand: config.json `adapters.claude.telemetry` says them, `brain ipc claude-settings` renders them and
`install.ps1` adds them to the user settings (additions only), `otelHeadersHelper` included once the collector
requires the token (docs/mcp.md, « Claude Code's export settings »).

### The brain's read API: `brain serve`

`brain serve` keeps the brain loaded in one process and answers reads on loopback in JSON
([`docs/serve.md`](docs/serve.md), `brain.readapi`, the contract `brain-api/v1`): `/v1/health`, `/v1/projects`,
`/v1/items` (the filters of `brain items`), `/v1/items/<id>`, `/v1/queue` and `/v1/decisions/pending`, each
`?project=<id>`, each body the command's own `--json` document in an envelope `{v, generated_at, project,
source_mtime, data}`. Each project's graph is loaded once and its answers kept until its files change, so a read takes
milliseconds instead of a command's seconds. It is read only (GET and HEAD), binds a loopback address only, requires
the machine's token on every path but `/v1/health`, refuses a foreign Host, Origin or Sec-Fetch-Site, sends no CORS
header, and refuses a project of the personal sphere. It starts no service: the hub page's bridge starts it as its
child (`--parent-pid`), and it prints its URL as one JSON line once bound.

### Claude Code's telemetry: `brain telemetry`

The sovereign stack's collector stores what Claude Code exports (its OTLP metrics and events) as JSON lines under
`<BRAIN_HOME>/stacks/sovereign/data/otel-collector/` (`metrics.jsonl`, `logs.jsonl` and their rotated backups). Its
processors keep no prompt, response, tool parameter or error text, and nothing that names the account (`user.email`,
the account's uuid and id, the system's user name): an MCP or a skill call keeps only its names
([`docs/mcp.md`](docs/mcp.md), « What the collector keeps »). `brain.otel` reads those files with the standard library,
at zero token, and drops the same attributes from files written before the processors did:

```bash
brain telemetry summary              # the last 7 x 24 hours: per UTC day, model and session, tokens by type, cost,
                                     # API requests, errors and retries; tool decisions; tool failures; hook p50/p90
brain telemetry summary --days 1 --session 1a2b --json
brain telemetry status               # the export on or off, the collector answering, each signal's last record
```

`--days N` is a rolling window (the last N x 24 hours), so the first UTC day of the table is partial.
`brain telemetry status` exits 1 when the export is on and the collector does not answer (a probe of its health
endpoint, 127.0.0.1:13133, bounded as a whole, no redirect followed), or answers while a signal has had no record for
24 hours (`--stale-hours`) although Claude Code wrote a transcript more than that after its last record: a collector
with no source looks healthy and records nothing. Claude Code exports only while a session runs, so a quiet spell is
a warning (no activity), not a failure. The summary names any attribute key outside the reviewed list
(`brain.otel.KNOWN_KEYS`), so that a key a new Claude Code version adds is reviewed before it is kept. The
transcripts stay the first source of the ledgers
(`brain usage`); the export adds Claude Code's own durations, permission decisions with their source and the API's
retries. Other readers iterate `brain.otel.records()` (one normalized record per data point or event). DuckDB is not
needed; where it is installed, it reads the same files directly, for instance
`SELECT count(*) FROM read_json_auto('<folder>/logs*.jsonl')`.

## The Claude Code hooks

`src/brain/adapters/claude/hooks/` is package data: `hooks.json` and a `.sh` launcher per hook, each running its `.py`
entry with `$BRAIN_PYTHON`, else the brain command's venv (`<BRAIN_HOME>/venv`), else `python3`/`python`. A personal
brain whose `source/packs.yaml` gives its core pack `hooks:` gets them copied into its own plugin by
`brain render --target claude --write`, at the version it pins; `inject-rules.sh` injects the files of config.json
`rules`, read from the flat `hooks/contract.txt` the render writes beside the hooks (the hook contract,
[docs/formats.md](docs/formats.md#the-hook-contract)). The guards never block a session on an error: without Python,
the call goes through. Each hook passes its `brain_version` to the Python it starts, and the SessionStart health says
when a session's plugin copy and the engine differ, or when two `.brain` folders exist.

**The locked floor** (`brain.floor`, [docs/guards.md](docs/guards.md#the-locked-floor)): the rules marked
`<!-- lock -->` and the guard's refusals of a push to main or master and of a forced push (config.json
`floor.refuse`), and of what would lift it (the config.json the guard reads, its pointer, a variable that chooses
it); a floor-only machine (`floor.only`) gets the locked rules alone, the floor's refusals, the secrets check and the
override protection alone, and no memory sync, until it is adopted. A machine with the floor on is locked by the
owner's elevated `brain floor lock --apply` (its plan prints one command line to run from Win+R with
Ctrl+Shift+Enter, no shell): the floor's copy goes to `<ProgramData>/Brain`, a compiled copy of the guard to
`<Program Files>/Brain/guard`, and Claude Code's managed settings get `allowManagedHooksOnly` with the plugin's hooks
declared from that copy (exec form; the judging ones block when they fail, Claude Code v2.1.295 or later), out of a
session's reach; on a floor-only machine the guard refuses every call until then. `brain floor status` says whether a
session can change them and whether the managed hooks are in force (Claude Code's managed sources are first-wins:
server-managed settings or an HKLM policy skip the files). On a floor-only machine with `floor.acl` (off by default,
Windows), the lock also denies the account the sessions run as any change of its Claude Code settings, hooks, skills,
commands and agents and of its projects' `.claude` settings, whatever writes them (`brain floor lock` prints the
command line with `--account <SID>`); `brain floor unlock --apply` gives them back.

A hook costs every tool call its time, so the launchers start nothing they do not need: they read their JSON and find
Python with bash builtins (`hooks/common.sh`, no `$(...)`), and `guard.sh` starts Python only for a shell command that
may write, names `gh`, a program of the owner and power guards, `claude` then `plugin` or `skills` then `add` (whatever
comes between: a quoted `claude.exe`, global options, a line continuation), or git other than to
read (`git [-C DIR] status`, `log`, `diff`, `show`, `rev-parse`... without `--output`, in a folder that is not the brain's home:
`brain.guards.GIT_READS`, checked against the guards' tables). In Python a guard reads the registry through libyaml and does not import `urllib.request`.

**The owner's gestures** (`brain.gestures`, [docs/guards.md](docs/guards.md#the-owners-gestures-declared-once)): every
command or flag only the owner runs (`brain usage allow`, `brain schedule install --apply`, `brain vault open`, `drill`,
`device init`, `reseal --apply`, `brain update`, `brain uninstall --apply`, `brain queue apply`, `brain handover root`,
`brain ipc otel-headers`, `install.ps1 -Apply`) is declared once; the owner guard and the command line read that list,
and a test checks that each one is refused to an agent's session. config.json `guards.owner_strict: true` adds the
refusals 0.5.1 brings (off by default). `guards.gestures_wide: true` (off by default) matches them through words the guard
cannot resolve (`brain schedule install $FLAG`) and Python's inline code that drives brain's modules, the MCP server's
too. `guards.gestures_session_markers: true` (optional, off by default) makes the acting gestures refuse themselves
while any agent marker is set (the variables Claude Code sets for each session too), not only `CLAUDECODE`.

**The automation catalogue** (`brain.gestures.CATALOGUE`, [docs/automation.md](docs/automation.md)): every recurring
owner gesture, the ones a session runs too (the engine clone's pull, a session's archive, Remote Control at a
hand-over, the merge go, a workflow's launch) and each owner-only command above, with its stable id, its ceiling
(`manual`, `ask` or `auto`: the highest level the engine allows), its level today, its conditions, where it runs and
its floor category; the floor (the never-grantable categories, the elevated terminal, the rules' text, raising a
level) stays `manual` whatever a config says, and a level above its ceiling, unknown or unreadable reads `manual`.
`brain automation list [--json]` prints it, read only.

**The automation levels** (`brain.automation`, [docs/automation.md](docs/automation.md#the-levels-configjsons-automation-section)):
a gesture's level is the engine's default (today's behaviour), then config.json's `automation` section
(`{"v": 1, "levels": {"session-archive": "auto"}}`; raising a level is the owner's, by their merge of config.json),
then `<BRAIN_HOME>/automation.json`, a machine file of the same shape that may only lower one. A config.json that
`$BRAIN_CONFIG` names never raises a level above the one found without it (the engine's default when none is
found). Fail closed: a level above its ceiling, unknown or unreadable, a floor gesture's, and a section or file this
engine cannot read, read `manual`; an id the catalogue does not hold is ignored with a note. `brain automation
explain [GESTURE] [--json]` says where each level comes from; `brain config --check` and `brain check` refuse a floor
gesture set above `manual`. The guards enforce them (below).

**The levels enforced** (wi-brain-automation-guard,
[docs/automation.md](docs/automation.md#enforcement-what-the-guards-make-of-a-level)): the guard reads
`session-archive`'s and `handover-remote-control`'s level on each `archive_session` and `set_remote_control` call
inside its conditions (`manual` refused, `ask` the guard's own ask, the card, whatever the tool's native rule,
`auto` allowed with no card; `ask` reads `manual` in a permission mode with no card, `bypassPermissions` or
`dontAsk`); `brain permissions render --level user` writes each tool's level as its native rule (allow, ask or deny)
and takes the other verdicts out; in an agent's
session `brain refresh` and `brain release apply` pull the engine clone at `auto` only. A gesture of the owner's
terminal stays refused to a session at every level.

**The proofs of the brain's home** (`brain.stampguard`,
[docs/guards.md](docs/guards.md#the-proofs-of-the-brains-home)): the owner guard (check `override`) refuses a session's
tool edit or shell call that writes, moves, removes or links a stamp the push guard and the merge gate read in
`<BRAIN_HOME>` (`public-check/`, `reviews/stamps/`, `merge-ready/`) or a cache a guard answers from (`cache/never.json`,
`cache/yaml/`...). Reading them is free; `brain check --public --history`, `brain review` and `brain merge-ready` write them.

**The archive's scope** (wi-brain-archive-auto-never-seen): `automation.archive_scope` at `chain` lets a coordinator
archive the finished sessions of the coordinators it relieved too, inside the same conditions; by default,
`children`, only those it started and its predecessor
([docs/automation.md](docs/automation.md#the-archives-scope), [docs/guards.md](docs/guards.md#the-archive-case)).

**The machine's token** (`brain.tokenguard`, [docs/guards.md](docs/guards.md#the-machines-token)): under config.json
`guards.refuse_token_read: true` (off by default), the owner guard (check `token`) refuses a session's `Read`, `Grep`,
tool edit or shell call that reaches `<BRAIN_HOME>/ipc/token` (or `$BRAIN_IPC_TOKEN_FILE`), as it refuses `brain ipc
otel-headers`: `cat`, `Get-Content`, a copy of the file, its folder or `<BRAIN_HOME>`, a redirection, a glob, a pipe,
inline code or a heredoc that names it, a link to it; `ls`, `stat`, `Test-Path` and `brain ipc token` pass. Read and
Grep go through the opt-in hook `tokenguard.sh`, registered only when the key is on. The MCP server runs the check
under the same key (optional, off by default), and redacts the token from every answer whatever the key.

**Egress** (`brain.egress`, [docs/guards.md](docs/guards.md#egress)): under config.json `guards.egress.on: true` (off
by default), an outbound call (`WebFetch`, `WebSearch`, an MCP tool of no local server; `curl`, `wget`,
`Invoke-WebRequest`, `gh gist` in a shell call) that carries the brain's private content (a secret, a private id or
ADR title, a passage of the owner's rules or notes, a file whose store's class keeps it from third parties) to a
destination outside `guards.egress.allow`, and a `git push` of a registry repo to a remote outside the registry, get
the owner's card (`guards.egress.mode: ask`, the default), a refusal (`refuse`, override `BRAIN_GUARD_ALLOW=egress`)
or a note (`warn`), each in the guards ledger. While config.json cannot be read, a call that carries such content is
refused, the reason naming what to repair, and the others pass. The outbound tool calls go through the opt-in hook
`egress.sh`, registered when the key is on (or when the render cannot read config.json).

**The read hint** (`readhint.sh`, `brain.readhint`, PreToolUse on Read, Grep, Bash and PowerShell) never refuses: when
a call reads a registered brain's graph YAML (a store's `nodes/` or `edges/`, or the store), its decision log, its
journal or a generated view (`*_graph.md`, `decision_queue.md`, `FEATURES.md`) by hand, it adds one line of hook
context naming the command that answers, with the id the call looked for when it names one (`brain --project P item
show wi-x`, `brain adr show`, `brain journal last`, `brain items`, `brain next`, `brain decision pending`, `brain
features`). A shell command counts only when it reads (`grep`, `rg`, `cat`, `head`, `tail`, `sed`, `awk`,
`Select-String`, `Get-Content`...); "registered" is a project of the registry or a worktree of its checkout (read from
the worktree's `.git` file, no git started). Claude Code starts it only on a likely hit: each of its hooks carries an
`if` condition (a permission rule: `Read(//**/journal.md)`, `Bash(*decisions.md*)`...) naming the files it hints
about, so a Read, Bash or PowerShell call that names none starts no process at all; Grep's path is a folder or a glob,
which a rule cannot match, so a Grep call still starts it. The rules do not overlap, so a call that names one brain file starts it once (one that names two kinds may start it twice: Claude Code runs every matching hook). What gets through still stops in bash builtins when its
JSON names none of those files (the conditions only narrow), the Python path, about 0.4 s, taken only on a hand read
of a brain file. Measured on the owner's machine over a week before the conditions: 4,854 of 4,981 runs stopped at
the bash fast path, each a bash start of about 85 ms on Windows; on a shell call it runs beside `guard.sh`.
Read and Grep had no hook before it, so it is **opt-in**: `brain render --target claude` (`brain sync`) registers it
in the core plugin's `hooks.json` only when the brain's `config.json` says `"hints": {"read": true}`; by default it is
not registered and no call pays its cost (the script ships either way, `brain.render.OPTIONAL_HOOKS`). To turn it on,
set the key, run `brain sync` and restart the sessions; while it is on, `BRAIN_READ_HINT=0` turns it off in a
session.

**The background waiter's hint** (`waithint.sh`, `brain.waithint`, PreToolUse on Bash and PowerShell;
wi-brain-stuck-waiters) never refuses either: a call run in the background whose `until` or `while` loop has no
bound gets one line of hook context: bound it (`timeout 1800 bash -c 'until ...'`), make it exit when its file or
process is gone (`[ -e run.log ] || exit 1`, `kill -0 $pid || exit 1`), and stop the session's background tasks
before deleting their logs or venvs. A bound is a `timeout N` wrapper or a `-Timeout` parameter, a counter (`seq`, a
variable compared), a clock (`$SECONDS`, `date +%s`, a Stopwatch, `Get-Date`), a process check (`kill -0`, `ps -p`,
`pgrep`, `Get-Process`, `Wait-Process`) or a check that the file is still there which leaves the loop (`|| exit`,
`then break`, `{ break }`); a loop whose own condition waits for a file to appear or compares a count read from a log
is no bound, and a `while read` loop is no wait. The word `until` or `while` in a quoted text or a comment can still
draw the line (a hint: it costs one line). In wave 0.3.2 two such loops spun on logs their sessions had deleted, and
the sessions could not be archived (lesson les-brain-unbounded-background-waiter). Claude Code matches a hook's `if` condition against each simple
command of the call, never the loop's keyword, so it starts this hook only when one of them names `sleep`
(`Bash(*sleep*)`, `PowerShell(*leep*)`: what a wait loop's body runs; a busy loop with no sleep is not seen); its bash
then stops at once for a call not run in the background or with no `until` or `while`; a foreground call is bounded
by the tool's own timeout, a Monitor by its own. Always registered;
`BRAIN_WAIT_HINT=0` turns it off. The brief's after-merge lines and close-item's step 5 say the same: no background
task left at the cleanup or the archive.

Two guards keep what a session brings in and what it records clean (the runbook: [`docs/guards.md`](docs/guards.md)):

- **Third-party kits** (`guard.sh shell`, check `third-party`): a session never installs or runs a third-party kit. A
  download fed to a shell or an interpreter (`curl ... | sh`, `curl ... | bash /dev/stdin`, `bash <(curl ...)`, `sh
  -c "$(curl ...)"`, `eval $(curl ...)`, `bash <<<"$(curl ...)"`, `iwr ... | iex`, `iex (irm ...)`), `claude plugin
  install` (and its `--marketplace`) and `claude plugin marketplace add` from a source outside the owner's list
  (config.json `adapters.claude.sources`; the brain's own marketplace always passes) and `skills add` (`npx`, `bunx`,
  `bun x`, `pnpm dlx`, `npm -w pkg exec`, `corepack pnpm dlx`; npm's Windows shims too: `claude.cmd`, `skills.cmd`,
  `npx.cmd`, `pnpm.cmd`, their `.ps1` and `.bat`) are refused, each an action for the owner's queue with its exact command
  (`brain queue add --kind action --guard <ref>`). A download to a file (`curl -o`) or read as data (`python3 analyze.py <(curl ...)`)
  passes; what the owner types in their own terminal is never seen. (`brain.guards`)
- **Conflict markers** (check `markers`): a git commit, or a merge, rebase or cherry-pick `--continue`, that adds
  `<<<<<<< `, `||||||| `, `>>>>>>> ` or a bare `=======` is refused with the file and line: the staged lines, commit
  `-a`'s, the paths the commit names, an earlier `git add`'s (`-A` or `-u` with no path: the whole worktree), and,
  during a merge, only the lines new against every parent; `brain check` fails on a store, journal, decision log or
  record file that holds one. A Markdown or reST setext heading (`=======` under a line of text; `.md`, `.qmd`, `.Rmd`,
  `.rst`, and `.txt` under a title no longer than the underline, so a half-resolved `requirements.txt` is still
  refused) and a file under a `fixtures` folder pass; a commit in a folder that is not yet a repo passes, as for git
  (any other git failure is logged in errors.log).
  (`brain.markers`)

Two of the PreToolUse hooks keep the owner's say over how sessions run (the runbook: [`docs/guards.md`](docs/guards.md)):

- **Session settings** (`guard.sh tool`, `brain.guards`): a session that changes Remote Control or a permission mode
  (`set_remote_control`, `set_session_permission_mode` under any MCP prefix, the app's `set_setting` for a Remote
  Control key) is refused, whatever the value, and the exact action goes to the owner's queue (`brain queue add
  --kind action --guard <ref>`). Its category, `security-settings`, is never grantable (`brain permissions`), and
  `BRAIN_GUARD_ALLOW` does not lift it, not even `all`: the owner switches it in the app.
  A `claude` command that would start a session with fewer guards (`--dangerously-skip-permissions`, `--bare`, a
  `--settings` that drops the hooks...) is refused the same way.
- **The usage governor** (`governor.sh`, `brain.governor`), before `start_session`, `Agent` and `Workflow`: it reads
  the cached quota readings (`brain usage quota --observe`), the sessions running and the brainstorms open on the
  machine (the desktop app's session files, else the session records), and the machine's committed memory and available
  RAM. It asks the owner
  from `warn` % of a quota window, refuses from `critical` %, refuses a new session past the parallel sessions cap
  (the smaller of `sessions` and what the week's room pays for), a new brainstorm past `brainstorms` (every project
  counted; a project's `usage: {brainstorms: N}` in `projects.yaml`, or a group's in `scopes.yaml`, lowers it, never raises it), a new
  session or workflow from `memory` % of committed memory (or, with `memory_free_gb` set, under that many GB of commit
  left, the percent not read) or under `memory_available_gb` GB of available RAM (an opt-in floor, 0 by default; both
  shown by `brain usage guard` and `brain status`, the refusal naming the one), or while the newest quota reading is older than
  `fresh_minutes`. With `usage.guard.wave_quota` (off by default; `{"ask_over_pct": 90, "max_streams": 3}`), a
  session started now is refused when its master already has `max_streams` live streams (its running or starting
  children in the desktop app), and asks the owner when the week's forecast at its reset plus the stream's estimate
  (its brief's `usd=`, else the median session's) goes over `ask_over_pct`; what it cannot read lets the start
  through with a note, and `brain brief`, `brain wave plan` and `brain usage guard` say how many streams fit now
  ([`docs/guards.md`](docs/guards.md), « The wave quota gate »). The thresholds are config.json `usage.guard`;
  `brain usage guard` shows what each tool would get now. A refusal names its reason and the allow that lifts it:
  `brain usage allow [--check NAME] [--hours H]` in the owner's own terminal (the guards refuse it to a session),
  which lifts the memory and session caps by default, a quota threshold or the wave quota gate's checks
  (`streams`, `wave_quota`) only by `--check`, a stale reading never; each allow and its end go to the guards ledger; or
  `BRAIN_GUARD_ALLOW=usage` (`usage:CHECK` for one). An allow holds on the machine it is typed on; with
  `usage.guard.allow_scope` `"account"`, its quota checks (`critical`, `warn`, `wave_quota`) and `--hours 0` hold on
  the brain's other machines of the same account too, sent through the seat stream, signed, for 24 hours at most
  ([`docs/guards.md`](docs/guards.md), « One lift for the account's machines »). Its decision takes under 50 ms for
  `Agent`, `Task` and `Workflow`, and for `start_session` with the wave quota gate off (with `allow_scope` `"account"`
  and only while a quota check holds, about 0.2 s more, and up to 3 s when it waits for a fetch, 5 s in all, a locked
  ledger apart); with that gate on, a `start_session` also reads the app's sessions, the transcript folders once and the
  children's tails: ~40-70 ms measured on a machine of 204 app sessions and a master of 5 children, bounded at 2 s.

The quota conversion (`brain usage quota`) is per plan: only the readings of the plan in force (config.json
`usage.plans`) count, and until the plan has 3 converted readings it says "uncalibrated", does not convert the week and
estimates the 5-hour window from its latest reading and the ledger's cost since.

It is per account too (`wi-brain-quota-pools`, a first slice): the forecast, its conversion and its pace read the
readings and the sessions of one account, the one of the session that runs it (its seat's, above). While one account
is named on the machine, the figures are the same as before (two warnings may show: see the end). With several, an
`account` line says what was set apart:

- another account's readings and spending are left out, and an account with fewer than 3 converted readings says so: it
  never borrows another's conversion, pace or reset (`--observe` without `--resets` neither);
- a session whose account is not known (no session record names it, nor an entry of `usage.accounts` with a `since`)
  counts in the percent and the pace, never in the conversion, and its cost is said; a reading beside more than a tenth
  of such spending is not converted, nor a weekly one beside less than $100 of the account's own. A session still
  labelled with the old account after a switch is left out: until its next record the percent now may read low, and the
  percent per $, with the guard's cap, too strict;
- a reading that names no account (one from before seats) is not converted, and said; in the account's own window, the
  latest is the percent now when it is higher than the account's own;
- when the session's own account is not known, every account counts, as before, and the line names them.

The advice, which `brain status` and `brain wave plan` repeat, says whose forecast it is.

A seat that keeps no `login` gives a new account the name of the default seat. The readings show it when two of them
give two resets while a window still ran, or when the percent falls inside one window: a `windows` or a `fell` line
and the advice say so, and the level stays as it is. `brain seat set ... --login` (above) tells the accounts apart
from then on; the readings noted before keep their name. The forecasts of several machines are not summed yet.

The token ledger (`brain usage`) reads each session's subagents and workflow agents with it
(`<session>/subagents/agent-<id>.jsonl` and `<session>/subagents/workflows/<run>/agent-<id>.jsonl`): their cost is in
the session's cost and hours, so the quota forecast and the governor count it, and a message is counted once, as the
subagent's, should the parent's transcript copy it. `brain usage` says whose the cost is (main threads, subagents,
workflows), `--by workflow` lists each run (its agents, phases and the session that launched it) and `--by agent` each
agent's label (the `description` of its `.meta.json`, else the run's `journal.jsonl`). `--by role` groups the agents by role (a workflow
agent's label before its colon, `verify:<finding>#0`, else its phase; a subagent's type) with each model's count and
how many ran off config.json `brief.agent_models` (`{role: model}`, default `{"verify": "sonnet"}`: the verifiers
and skeptics on the smaller model, every other role on the session's); an agent whose model is unknown (stopped
before its first reply) is counted apart, not off the map. `brain usage quota` measures
the cost of a session-hour, the agents' included, as information: the governor's parallel-sessions cap uses it only
with `usage.guard.session_hour_measured` true (default false), and then when it is above `usage.guard.session_hour_usd`;
`brain usage guard` shows the measured value and whether it is applied. The `--by` tables that read the ledger's rows
alone (a part of the sessions, session, family, workflow, day, week) are built in `brain.usage_tables`; `brain.cost`
picks a dimension's builder, adds those that read the backlog (item, theme, milestone) and sorts the rows. The
report's text (its header, then each table under its title) is written by `brain.usage_text`. How the scanner reads a
tool call (a shell command's programs and subcommands, a message's phase) is `brain.usage_shell`.

**Where the tokens go** (`brain usage --by context` and `--by output`, `brain.spend`, zero token): the scanner keeps,
per session, each message's context and cost and each output put into the context, the main thread's and its agents'
apart. `--by context` gives the cost by token kind (cache read, cache write, output, input) and the context reloads,
the base (the first message's context) of the sessions and of their agents and what re-reading it costs, and the
messages and their cost by the context they were sent with (100k buckets) per role: a coordinator (a session that
started two sub-sessions or more), a sub-session, any other session, the agents apart; then the hand-over simulation:
each session replayed with a hand-over each time its context passes 300k, 400k or 500k above the last restart, a fresh
session restarting at 120k; what it saves in cache reads, less `--handover-usd` per hand-over (default 3: the note,
the restart, the cache written again), and the ceiling that saves the most for each role. `--by output` ranks each
kind of output (a tool's result by tool, a shell command's by program and subcommand, prompts, injected text,
attachments such as the skill listing or the deferred tools, a hook's context by event) by its downstream cost: its
tokens (estimated at 3.6 characters a token) written once, then re-read by every later message until a compaction.

**Where a session ran** (`brain.provenance`, wi-brain-session-provenance, wi-brain-sr-provenance-fields): the
session record also holds the model's `provider` (anthropic, bedrock, vertex, foundry...), the `harness` that ran it
(claude-code, cursor...; it takes over `tool`, still written for older engines and read when `harness` is absent) and
the `account` it ran on with its `plan`; `brain usage` and `brain status` read them, and compute them for a session
whose record does not hold them. The Stop hook takes the provider from the session's own environment (Claude Code's
`CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY`), else from the account's `provider`,
else from the model's id (`us.anthropic.claude-...` or an ARN: bedrock; `claude-...@<date>`: vertex; `claude-...`:
anthropic). The account is an **alias the owner chooses**, set in config.json `usage.accounts` (the one in force from
each `since` day, an entry that names the session's `harness` first), or named by `BRAIN_ACCOUNT` in the session's
environment (an owner running two accounts on one machine, or switching within a day), or given by the session's
seat (« The seat » above: the one `BRAIN_SEAT` picks, else the one that keeps the Claude account the session runs on,
else this machine's default seat, which comes before
`usage.accounts`: config.json is the same on every machine, `machine.json` is this machine's); its plan is the
entry's `plan`, else the seat's, else `usage.plans`. The record's `seat` is `<machine>/<harness>/<account>` once
the account is known. `since` is a UTC day (YYYY-MM-DD), compared with the UTC day the session started: without
`BRAIN_ACCOUNT`, an account switched within a day takes that whole day, the sessions before the switch included. An
alias is never an e-mail address nor an account id: such a value is never written (the hook ignores it, takes
config.json's account and says so in `errors.log`, without the value), an SR or a config.json that holds one is
refused by its schema, and a ledger row that would carry one (a later scanner's, another harness's adapter) shows as
`(masked)`. Nothing reads Claude Code's telemetry nor its credentials. Of its state file (`.claude.json`) one field is
read, the id of the account the CLI is logged in with, to compare its digest with the one a seat keeps (« The seat
follows the Claude account in use »); the id is never kept, printed nor logged. `brain record sr` and `brain record backfill`
take what the session's snapshot captured (the Stop hook's, from the session's environment), and a record backfill
rebuilds keeps the values it had. A report reads a ledger row's own fields first, then the snapshot's, then
config.json and the model.

```json
"usage": {"accounts": [{"alias": "personal", "plan": "Pro"},
                       {"alias": "work", "plan": "Max", "since": "2026-11-05"},
                       {"alias": "ide", "plan": "Team", "harness": "cursor"}]}
```

`brain usage` adds a « where » line (each provider's, harness's and account's cost and share; `--json`: `sources`),
and `--by provider`, `--by harness` and `--by account`; `brain status` shows the same breakdown in its tokens row
(`--json`: `tokens.sources`). A token-ledger row is read at report time (what its session's Stop hook captured, then
its model, its day and `usage.accounts`), so the
sessions scanned before keep working and an alias set later applies to them; an account that is not an alias shows as
`(masked)`, an unknown one as `(none)`. The reader of another harness's sessions comes with that harness's adapter.

The session record (`brain capture`, the Stop hook) holds the brief's `task_class` (trivial, standard, strategic,
brainstorm) and `ultracode` (whether it was on at any time), so the ledgers tell ultracode spend apart. The capture
hooks run `brain.capture` (`capture.sh <event>` runs `hooks/capture.py`, which calls it with the brain command's
venv): it reads the hook's JSON on stdin and appends the session events, the session-record snapshots and the action
records to `<BRAIN_HOME>/ledger` at zero token; it prints nothing and never fails the session (its errors go to
`ledger/errors.log`, moved aside each month, or past 1 MB, as `errors-YYYY-MM.log` and kept six months;
`BRAIN_CAPTURE=0` turns it off). Every append-only ledger (the exec ledger, the capture ledgers `ar`, `ddr` and
`events`, the guards, queue, answers and cockpit ledgers, the quota readings, the session starts in `usage/`, the
notify audit and its held messages) is appended in one write
under its folder's lock (`exec.lock`, `brain.timing.append_text`), so that sessions writing at once neither lose nor mix
a line. The session snapshots, states, reports and plans under `<BRAIN_HOME>/sessions` and the
budget watch's states are written through `brain.stateio` (a backup beside each, an atomic write; a newer brain's left
to it): [docs/formats.md](docs/formats.md) gives each file's policy and each log's retention. With `config.json`
`integrity.sidecars: true` (or `BRAIN_STATE_INTEGRITY=1`; off by default) each of these files gets a sha256 sidecar
(`<name>.sha256`), checked at each load: a file that rotted is set aside with a note.

An action the capture hook could not confirm because git was too slow (20 s for a call's lookups) is a line of
`ledger/errors.log` too, with what to do. A commit it could name is recorded without its items; `brain record
backfill` completes it from a checkout that has the commit, unless `brain record ar --import` recorded it first. One
it could not name, the backfill finds in the transcript when its message is in the command. A tag, or a push git
printed nothing for, is in no transcript: check that it was made, then record it by hand (`brain record ar --kind
tag|push --repo OWNER/NAME ...`). The backfill gives git longer; its report counts what git is still too slow for
(`git too slow: ...`) and leaves it to the next run. A registered repo that never answers holds back no other repo's
commit, as long as its own files name it.

**The engine times itself** (`brain.selftime`, local only, zero token). Every `brain` command and every hook writes
one exec event (task `brain <command> [<subcommand>]` or `hook <name>`, a bash-only run marked `[bash]`, the engine's
version, its duration from the engine's import or the hook's first line, its exit) to
`<BRAIN_HOME>/ledger/engine/exec-<yyyy-mm-dd>.jsonl` (`exec-bash-...` for the bash fast paths; one file a day since
0.7.1: on Windows an append to a file of 5 MB or more cost every hook ~0.3 s, seconds under load); every error a hook
or a command catches becomes an error event in `error-<yyyy-mm>.jsonl` (its exception class and the engine's
`module:function`, never its message, whose text stays in `ledger/errors.log`). The last three months are kept.
`brain perf --engine` tells load from code (docs/performance.md, « Load or code ») and lists the slowest commands and hooks, the regressions from one engine version to the next, the
hooks' blocking time per week and the errors caught; `brain alerts` raises a hook or a command that caught the same
exception 3 times in 24 hours, and a hook Claude Code killed at its timeout in 24 hours (`hook-timeout:<script>`,
from the transcripts' `hook_cancelled` entries: a killed hook writes no event; error for a guard and inject-rules,
warn otherwise), on the brain's own project. `BRAIN_SELFTIME=0` turns it off. Since the release after 0.8.0 a
Python run's exec event also says who ran it and what it cost (`wi-brain-exec-event-enrich`), read once at its end:
`session_id` (the agent session's, `CLAUDE_CODE_SESSION_ID`), `ppid`, `cpu_time_s` (the process's own CPU seconds,
its children not counted) and `peak_rss_mb` (its peak resident memory, MiB); each is optional, left out when it
cannot be read and read as unknown when missing, never as 0 (the bash fast paths and older engines write none). The
read costs ~12 ms on Windows (ctypes' first import), counted in a hook's `usage` step and outside `duration_s`.

**Hook timeouts** are sized for a loaded machine (`hooks.json`, measured 2026-11-27: 308 kills in the transcripts, the
SessionStart hooks killed together when a start ran beside `brain check` and `brain tidy`): 30 s for every guard
(the guard, the governor, the token guard: a guard killed lets its call through, so the limit is generous and the
work kept fast) and for the rules (`inject-rules.sh`, which starts no process); 15 to 20 s for the hints and the
start notices; 10 s for the hooks that hold every prompt or call (midsession, budget). A session whose start left no
trace of the rules injection (`<BRAIN_HOME>/session-rules/<session>.ok`, written by inject-rules once the rules are
out) is told so at its first tool call by the budget watch, with where to read them.

**The guard's time by category** (`brain perf --categories`, `brain.hooktiming`, since 0.8.0): each guard run's exec
event names the path its call took (`category`: prefilter, cannot-run, edit, read, tool, remote-control, archive,
shell, shell:gh, shell:git, shell:commit, shell:push) and the seconds of its parts (`steps`: the start, the config
read, the parse, each check, the ledger writes). The view gives per hook and category n, mean, p50, p95, p99 and max,
the slow runs with why (their largest steps), `--kills` the timeout kills from the transcripts filed under their tool
call's category, and `--propose` a soft deadline per guard category (p99 x 2 within 5-24 s, as `config.json` would hold
it). docs/guards.md, « Timing by category ».

**The guard's soft deadline per category** (`brain.guards`, since 0.8.0): the guard judges a call within its
category's deadline, counted from guard.sh's first line (`config.json guards.deadlines`, else shell 17 s, edit 5 s,
tool 6 s, commit and push 24 s), inside the one 30 s harness entry. Out of time, a commit, a push or a session's
security setting is refused (out of time, retry), `archive_session` asks the owner's card, any other call goes
through; `guards.deadline_fail` only tightens. The deadline follows the machine, longer only and within 24 s: the one its
own last 7 days ask for (`brain sync` measures it once a day), and 24 s at once when the start alone ate half of it.
guard.sh stops a Python still running at 28 s (`BRAIN_GUARD_KILL_S`) and
decides the same way. docs/guards.md, « Soft deadline by category ».

```
brain perf --engine [--since 7d] [--task guard] [--json]
brain perf --categories [--since 28d] [--task TEXT] [--top N] [--kills] [--propose] [--json]
```

**Command adoption** (`brain perf --usage`, `brain.adoption`, zero token) crosses the CLI registry (every command,
and each subcommand of a family, as the exec ledger names them) with those events and with this machine's session
transcripts of the period (28 days by default): each command's runs, split into those a session typed itself in a
shell (a command at the start of a part of the line; a quoted text or a heredoc runs none) and the others (a hook, a
scheduled task, a script: the ledger's runs less the sessions', never below zero, so when the transcripts go further
back than the ledger a command may show runs by a session only); the commands that never ran; the Read, Grep and
shell reads of a registered brain's graph YAML, decision logs, journals and generated views that a read command
answers; the hand edits of the files a command writes or regenerates; a feature marked have whose command modules
never ran; the sub-sessions started against the runs of `brain brief`, `brain collisions` and `brain wave plan`. Each
gap comes with what to propose, of three kinds: hint (the read hint), procedure (a procedure line), wire (a hook, a
schedule or a procedure, documented, or retired); nothing is refused. A command whose module declares how it is
reached without the CLI (`RUNS_VIA`, « Adding a command »: wired by a hook, another command or a schedule, or run on
demand) is listed apart with that line, not as a gap, and does not make its feature unused; close-item's step 2b
runs `brain cost review --record`, so that command shows as a gap again if the procedure stops running it. Run it
after each wave. It
is a flag of `brain perf` rather than an audit lens because it reads what ran on a machine, as perf does, not a repo's
code.

```
brain perf --usage [--since 28d] [--top N] [--json]
```

**The usage counters** (`brain usage --kind`, `brain.tooling`, zero token) rank every kind of tooling by a stable tool
id (`brain.toolids`), so that what serves daily and what never does can be told apart: per tool, its calls, the
sessions and projects that used it, the token cost that can be attributed (the share of its messages' cost, the
turns a skill drove, the size of what it read or injected, at four characters a token) and its last use. The kinds:
`skill` (a Skill call, a slash command, a Read of its SKILL.md or an Agent's prompt naming it: one id,
`plugin:name`, whatever the form), `rule` (a Rule node of the scope a session cites, an instruction file it loads or
reads, named relative to its project's root), `command` (a brain command, program and the registry's subcommand, never
an argument), `script` (any other program), `mcp`,
`tool` (Claude Code's own), `hook` (`<event>:<matcher>`), `guard` (the refusals by guard), `plugin` (its skills and
its servers' MCP tools) and `scheduled` (the schedules of this machine and their runs in the engine's exec ledger).
The session transcripts are the first source (the token ledger's rows, rescanned once by its scanner 4); the
OpenTelemetry export (`brain telemetry`), when the collector runs, adds every hook run with its duration, the tools'
durations and the calls a hook or a rule rejected; the guards ledger names the guard of each refusal, joined to the
transcript by tool use id so a refusal is counted once. A skill, rule, brain command, MCP tool, hook, plugin or
schedule unused for 30 days is marked « retire or merge » (a brain command a hook, another command or a schedule runs,
`RUNS_VIA`, or that the machine's exec ledger saw run, is not); programs and guards are never marked. Skills, rules,
brain commands and schedules are marked against an inventory of what is there; MCP tools, hooks and plugins have
none yet, so only those seen before in the ledger and silent since are marked. A session
counts for its project, and the inventory is the projects' in scope: `--project` never shows another project's
counts. `--json` adds `misses`, the replay of the sources against each other (refusals the ledger and the transcript
hold alike, hook runs only the export saw, tool calls the transcript and the export count differently).

```
brain usage --kind all|skill|rule|command|script|mcp|tool|hook|guard|plugin|scheduled [--since 30d] [--top N] [--json]
```

## Data classes and the vault

Every store of a brain declares a data class in `config.json` (`classes.stores`: public, private, confidential,
sealed, resident, secret, `tenant:<id>`), and the class says where it may go and how; `brain check --all` refuses a
store without a class and a destination its class forbids, and `brain init` writes a starting block. Each store the
engine writes under `$BRAIN_HOME` has a suggested class and a format class: one a brain does not declare takes its
suggested class (never looser than sealed) and is noted, never failed (`brain classes --suggest` prints the lines to
declare), and the desktop app's session metadata is read through a closed list of keys, never its texts. What leaves a
machine is sealed client-side to public keys (`brain vault`: age, gpg as the fallback), to a device key per machine,
kept in the OS keystore, and an offline recovery key: two recipients at least, proven daily by a canary per recipient
(`brain health vault`). When the recipients change (a lost machine, a revoked heir, a rotated key), `brain vault
reseal` seals the kept copies again to the current set. Opening, drilling, and creating or rotating a key are the
owner's acts, refused in an agent session. The owner's steps, the canary's scheduled task per system (with `--due`,
its catch-up at logon after a boot), the rotation and what to do with a lost key are in the runbook,
[`docs/vault.md`](docs/vault.md). Until a data remote exists,
what leaves waits in a sealed local spool: `brain spool push`, run by hand, seals the changed stores of its set (the
ledger, the usage, the session records by default) after a secret scan, sends them to `spool.remote` when one is set,
each copy checked by sha256, and `brain health spool` gives the last push's age. The session archive (opt-in,
`session_archive.enabled`) puts the agents' quiet transcripts into the spool: each row a residency filter of the
owner's matches dropped, scanned by the engine's patterns then gitleaks (absent or failing: nothing archived), sealed
and indexed by session record (`brain session-archive run [--dry-run]`).

A file too big for git (a video, a book, a dataset) goes to the sealed object store, a folder on another disk, and git
holds its pointer: `brain blob put STORE FILE`, `brain blob get POINTER` ([`docs/blob.md`](docs/blob.md)).

```
brain classes [--check] [--suggest] [--matrix] [PATH...]
brain vault status | seal STORE | canary [--due HH:MM] | recipient add NAME [--replace] | recipient remove NAME | reseal [--apply]
brain vault reseal --pq [--key NAME=age1pq1...] [--apply]     # every key to post-quantum together, in one sitting
brain vault device init [--rotate] | device forget-previous | open FILE | drill RECIPIENT
brain health vault
brain spool push [STORE...] [--dry-run] | status | verify
brain health spool
brain blob put STORE FILE... | send | get POINTER | status | verify | free [--apply]
brain session-archive run [--dry-run] [--max N] | status
brain health session-archive
```

## Identity: members and signed answers

A brain may declare its people in `members.yaml`, beside `config.json` (`schemas/members.schema.json`, class
confidential): each person's `person_id`, public SSH ed25519 signing keys and age recipients, their accounts, the
organizations and tenants, and their roles per project or tenant. An answer to a decision of the owner-decides class
(money, keys, accounts, visibility, heirs, scheduled tasks) may then carry a detached signature,
`records/ddr/<id>.sig`, made by a decider's key in the owner's own terminal (`ssh-keygen -Y sign`, namespace
`brain-decision`); the engine only verifies it with the public keys, and never generates, reads or prints a private
key. An answer relayed by a session is marked unsigned on the board (`brain decision view`), and `asked.by` names
the asking session, else the owner: never `unknown`. `brain check` reports the unsigned answers and the signatures
that do not verify as warnings, as errors under `config.json` `identity.require_signed: true`; without
`members.yaml` nothing is checked. The owner's commands (making the key, declaring it, signing a batch):
[`docs/identity.md`](docs/identity.md).

The `releaser` role's keys verify the engine's release tags: `brain identity allowed-signers --write` generates
`allowed_signers` beside `config.json` (namespace `git`), which `brain update` and the installer read before an
install ([docs/identity.md](docs/identity.md), « Signed releases »). The engine publishes its releasers' file at the
root of its repository: a brain that names no releaser of its own copies it beside its `config.json`, and anyone
verifies a tag by hand
with it ([`SECURITY.md`](../../SECURITY.md)).

```
brain identity check | unsigned [--write DIR] [--json] | payload ID | attach SIG|DIR... | allowed-signers [--write [FILE]]
```

**Access per person and per node** (`brain.access`, read only for now): `members.yaml` also declares `groups`
(nested) and grants on nodes of the scope tree, a person or a group with a `grade` (`viewer` < `contributor` <
`maintainer` < `owner`: read, propose, write, administer) and capability `roles` (`decider`, `releaser`, `auditor`),
optionally `since` and `until`; a grant holds down the tree by union, the highest grade winning, and `config.json`
`grades` renames the labels. `brain check` adds its reference checks to the identity findings (warnings, errors
under `identity.require_signed`), and `brain access explain PERSON [--scope REF] [--client C] [--json]` prints a
person's grade on a node, the grant behind each verb and an agent's reach (read and propose at most). Nothing is
refused by it yet; a solo brain sees no change ([`docs/identity.md`](docs/identity.md), « Access »).

## Adding a command

Each top-level command is a module of `src/brain/commands/`: its parser, its handlers and its lines of `brain --help`.
`brain.cli` lists that package, adds each module's parser in `ORDER` and hands the parsed command to its module, so a
new command is a new file and no shared file changes:

```python
"""``brain hello``: say hello (the module hello.py of the package)."""

from __future__ import annotations

from pathlib import Path

ORDER = 560          # its place in brain --help's list of commands
USAGE_ORDER = 550    # its usage lines' place in brain --help's epilog ({owner}: the owner's display name)
USAGE = """\
  brain hello [--name N]   say hello to {owner}, or to N
"""


def register(sub, ctx) -> None:
    hello = sub.add_parser("hello", help=f"say hello to {ctx.who}")
    hello.add_argument("--name")


def run(args, root: Path) -> int:
    print(f"hello {args.name or 'world'}, from {root}")
    return 0
```

- `register(sub, ctx)` adds the command's parser (its subcommands, an alias) to brain's subparsers; `ctx.who` is the
  owner's display name for the help, `ctx.by` their id, the default of a `--by`.
- `run(args, root)` gets the project's root: `--root`, else `--project`'s, else the nearest folder above with a graph
  store. A command that must run before any root is resolved (a hook, a machine-wide command, a repo that may hold
  no graph store) defines `early(args)`: its exit code, or `None` to go on to `run`.
- `PHASE = "early"` (early and no run) or `PHASE = "both"` (early, then run) declares it in the module itself; a
  module with `run` only declares nothing (`"run"`, the default). The handlers decide, the declaration is checked:
  `brain.commands._registry.undeclared()` lists a module whose `PHASE` is not the phase of its handlers, whose
  parsers are not its file name then its `ALIASES` (`ALIASES = ("hi",)`, passed as `aliases=list(ALIASES)`), or
  whose `NO_PROJECT` names a parser it does not register or sits on a run-only command, and
  `tests/test_cli_registry.py` fails on any. A new command touches no shared list: two command PRs no longer
  conflict in the test.
- Its documentation goes where its subject is; a read command gets its line in the README's list as a file of its
  own, `docs/fragments/readme-reading/<command>.md`, and `brain doc-fragments --write` assembles the list (a new
  format's row, likewise, is `docs/fragments/formats-table/<format>.md`). A list kept as fragments is never edited
  between its `<!-- fragments: ... -->` lines: the suite fails on a region that is not its fragments
  ([`docs/formats.md`](docs/formats.md), « Doc fragments »). Its lock entry moves by `brain contracts --write`: the
  file of its own command, `src/brain/contracts.lock/cli/<command>.json`.
- Every command runs under `brain.shutdown.graceful()`: SIGINT (Ctrl+C), SIGTERM, SIGHUP and SIGBREAK (Ctrl+Break
  on Windows) stop it with `Stopped` (a `KeyboardInterrupt`), so its `finally` and `with` blocks run and its locks
  are released; one that arrives inside `brain.shutdown.critical()` (each ledger line, each atomic state write)
  waits for the write to end, and one that arrives while the write fails still stops it. stderr names the signal;
  then, on POSIX, the command dies by the signal itself, so a shell sees 128 + its number (130 for Ctrl+C, 143 for
  SIGTERM) and stops a loop on it; on Windows it exits 128 + the number (149 for Ctrl+Break). `main([...])` called
  from Python returns that code instead. `brain timed` passes a signal sent to brain alone to its command (POSIX),
  and the text cockpit quits with 0 on Ctrl+C. A long command's own write that must not be cut goes in `critical()`, or through
  `stateio.write_atomic`; `taskkill /F` and SIGKILL cannot be trapped.
- `NO_PROJECT = {"hello"}`: no `--project` is added after its subcommand (the hooks', machine-wide commands); on a
  module with `early` only.
- A command line imports its own command module alone (`brain hello` reads `hello.py`, none of the others), and
  `brain --version` reads none: a module shared by many commands (`_common`, `tidy`, `detail`) imports at its top
  only what every caller needs. The budgets (the guard hook under 100 ms p95, a read command under 300 ms), the bench
  (`python -m brain.perfbench`) and the import-graph test that fails when a heavy module comes back into a hot path:
  [`docs/performance.md`](docs/performance.md).
- `RUNS_VIA = {"hello wave": "wired: the session-start hook runs brain.hello"}`: a subcommand that may never run
  from the CLI and is no gap, with how it is reached: `wired: ...` (a hook, another command or a schedule runs its
  code) or `on demand: ...` (run by hand when its occasion comes, an owner's gesture); `brain perf --usage` lists it
  apart. A test checks each entry names a real subcommand and says one of the two.
- What several commands share is in `_common.py` (the text options, the project, its store and scope) and
  `_stores.py` (the passes of sync, check and refresh); a module whose name starts with `_` is not a command.
- `brain audit` flags a parser added in `cli.py` and a module of `commands/` without `register` (the check
  `cmd.registry`). `tests/test_cli_registry.py` checks every module's contract and its declarations; `python
  tests/help_dump.py` prints every command's and subcommand's help and arguments: run it before and after a change
  of the parsers, and diff.

### A project's command plugin

A project brings its own subcommands through a plugin, named under its `plugin` key in `projects.yaml`, and `brain
<project> <subcommand> ...` runs them (`brain.plugins`): one command for every project. The value is an entry point
of the group `brain.plugins`, which the project's installed package declares, or `module:attr` directly (`module:`
names the module itself):

```toml
[project.entry-points."brain.plugins"]
demo = "demo_cli.brain:plugin"
```

```yaml
demo: {root: ../demo, title: The demo platform, plugin: demo}
```

The object is either a command module, with the contract above (`register(sub, ctx)` and `run(args, root)`, given
`args.project` and the project's root, its worktree when run from one), or a callable `main(argv)` given the words
after the project's name: a project's own CLI plugs in unchanged, so its console script stays a shortcut
(`demo cron list` is `brain demo cron list`). `brain --help` lists the plugged projects without importing them,
`brain demo --help` a command module's subcommands (a main gets `--help` itself); brain's own options (`--root`,
`--store`) go before the project's name. Each run is timed in the exec ledger as `brain demo <subcommand>`; a main
that returns a string fails with it as its message (`sys.exit(main())`'s convention). A registry without the key, or
with `plugin: null`, behaves as before, and a plugin that cannot load fails its own run only (exit 2). `brain check
--all` reports a value that is not a string and a project named like one of brain's commands, whose plugin never runs
(the command wins).
`brain status --project demo` and `brain status --all` show the project as any other.

The plugin also brings its cockpit panels and tabs, as data (`brain.plugin_panels`): a `COCKPIT` mapping beside the
object it names (or in its module; a callable that returns it works too). Each panel names where its rows come from
(`rows`: a JSON file under the project's root, a list of objects or `{"rows": [...]}`; or `read`: a `module:attr`
callable given the project's root), its columns, its sorts (the first the default), its filters, the field that
names a row and its help:

```python
COCKPIT = {"v": 1, "panels": {"runs": {
    "title": {"en": "Runs", "fr": "Exécutions"}, "rows": "out/runs.json",
    "columns": [{"key": "id", "title": "Id"}, {"key": "state", "title": "State"}, {"key": "score", "title": "Score"}],
    "sorts": ["score", "state"], "filters": {"state": ["all", "ok", "failed"]}, "help": "The last runs."}}}
```

`brain tui` reads the registry's plugins at its start and draws each panel (`demo-runs`) as one of its own tables: the
project selector, the search, the sorts and filters (`s`, `o`, `f`, `--sort demo-runs:state`), the saved views, the
column chooser, the palette, a row's detail and `--once` work on it. Its tab, `demo` (or one per entry of `tabs`), comes
after Resources with no number: a click, the palette or `ctrl+pagedown` reaches it, and `--tab demo` starts there. Its
rows are read at the cockpit's first read (until one passes) and at each probe (`r` reads them again); a file or a
read that fails keeps its last rows and shows the error, and is read again at the next probe. A name another project's
plugin has already, or one of the cockpit's own tabs, is noted and left out. Nothing of it is Textual code. A key this engine does not know is kept and noted, a
plugin that cannot be loaded is noted (a notification, or stderr with `--once`), and the other panels go on.

One such plugin comes with the `brain` command, `brain.shellhub`, for [shell-hub](https://github.com/RoJLD/shell-hub)'s
sessions and the coding agents of the machine. It imports nothing of shell-hub: it reads `hub sessions --json` and `hub
agents --json`, so `hub` must be on the PATH, in a version after 0.8.0. A project of the registry turns it on:

```yaml
shell-hub: {root: ../shell-hub, title: One hub for every shell, plugin: "brain.shellhub:main"}
```

Its tab, `Shells` (`brain tui --tab shell-hub-shells`), lists the Claude Code agents, those that wait for an answer
first, then the shell sessions, each with the command that reaches it and, with a hub after 0.10.0, the item it is for
(`brain:<project>:<item>`, as in the focus ledger) and what waits for its owner on it. As a project's command, the plugin hands its
words to `hub`.

## Tests

From a checkout of this repo, with research-graph from the same checkout:

```bash
pip install -e . && pip install --no-deps -e packages/brain && pip install pyyaml pytest "pytest-xdist>=3.5"
pytest packages/brain -n auto
```

The tests run as an invented owner, Ada (`tests/fixtures/brain/config.json`, set for every test by `conftest.py`
through `BRAIN_CONFIG`), with a temporary `BRAIN_HOME`; they need git, and bash for the hooks (Git Bash on Windows).
They read only fixtures, never a real brain's graph, records or rendered files: what checks a brain's own data is
`brain check` and `brain audit`.

Their environment is an allow list, not a deny list (`conftest.py`, `wi-brain-hermetic-tests`): every variable of the
families the engine reads (`BRAIN_*`, `CLAUDE*`, `GIT_*`, `RESEARCH_GRAPH_*`, `OTEL_*`), a GitHub token and the editor
are cleared for the run and again before each test, unless the conftest pins them (`BRAIN_HOME`, `BRAIN_CONFIG`,
`CLAUDE_CONFIG_DIR`, ...) or a test sets them; `BRAIN_TEST_ROOT` and `BRAIN_TEST_WORKERS` are kept, and an opt-in
such as `BRAIN_TEST_KEYSTORE=wincred` (the real Credential Manager's round trip) is cleared too but kept aside for the
one test that reads it (`conftest.opted_in`). git reads no system configuration and a global one that only points its
default ignore and attributes files at an empty one, so a user's `diff.noprefix`, alias or `*.log` ignore never
reaches a test. So the suite gives the same result from a terminal, a Claude Code session or CI.
`tests/test_hermetic.py` lists the variables the engine's modules, hooks and installer scripts read (whatever their
case) and fails on one the conftest leaves as the machine has it without a reason
(`PASSTHROUGH`: `PATH`, `HOME`, ...), and on any `monkeypatch.undo()` in the tests (it drops the conftest's whole
environment: `monkeypatch.context()` undoes only what it set).

`-n auto` runs them in parallel, one pytest-xdist worker per CPU thread: each test has its own temporary folder,
`BRAIN_HOME` and environment, so no test shares state with another. With `-n` and no `--dist`, `conftest.py` picks
xdist's `worksteal` scheduling (pytest-xdist 3.5 or later): a worker that runs out of tests takes some still queued on a
busy one, so the run no longer ends on one or two workers while the others idle; `--dist load` gives the old scheduling
back. A git repository in a test is a copy of a template made once per worker (`conftest.git_init`, the `git_repo` and
`make_repo` fixtures), not a `git init`. The test that calls the real docker client is marked `docker`: the CI runs it
apart, on one process (`pytest packages/brain -m docker`).
The cockpit's tests (`tests/test_tui*.py`) drive the Textual app and need the `tui` extra (Textual, psutil): without
Textual they are skipped. The CI installs the extra's packages, Textual pinned to 8 (the major its tests are
written against, while the extra accepts 1.0 or later; a package added to the extra is added to `ci.yml` too), so
they run there and the coverage counts them; `tests/test_ci_workflows.py` fails if a job that runs the suite stops
installing Textual before it.

The lite suite (`pytest packages/brain -m lite`, `tests/test_lite.py`) runs the stranger test's Lite scenario on the
checkout's engine (checked: the launcher imports this checkout's `brain` and `research_graph`) in a stranger's
environment: `docker`, `podman` and `gh` taken off the PATH and replaced by shims that leave a mark, the proxies
pointed at a local listener that counts its connections, no `BRAIN_GRAPH_PYTHON`, `brain refresh --offline`. Then
an ADR, the records' check, a sync, the capture hook; and it reads back what each wrote (the journal, the decision
log, the item, the DDR, the kanban and the queue regenerated with them, the links sync derived, the session event),
with no mark and no connection. One test, about half a minute; it needs the `brain` launcher of this Python (`pip
install -e packages/brain`): skipped without it on a machine, failed without it in the CI.

`BRAIN_TEST_WORKERS=N` sets how many workers `-n auto` (or `-n logical`) starts. Unset, xdist decides: its own
`PYTEST_XDIST_AUTO_NUM_WORKERS` if set, else one worker per CPU thread, psutil installed or not (the conftest keeps the
logical count: with psutil, which the `tui` extra brings, xdist would count physical cores only).
`BRAIN_TEST_WORKERS` wins over `PYTEST_XDIST_AUTO_NUM_WORKERS` and, unlike it, refuses anything but a whole number
with `-n auto`; an explicit `-n N` wins over both. More workers than CPU threads rarely help: on Windows the suite is
bound by process creation (it starts some ten thousand git processes, and an on-access antivirus scans each one),
not by the CPU. On a 16-thread machine, 24 and 32 workers ran no faster than 16, and on one run 24 workers starting
together timed out a worker's start.

`BRAIN_TEST_ROOT=<folder>` (made absolute; outside the checkout) moves the bulk of the suite's temporary files under
one folder: pytest's temporary folders, where the tests write their repos, brains and homes, under `<folder>/tmp`
(pytest keeps its numbering and its last three runs there; an explicit `--basetemp` wins), and the venvs the harness
tests build under `<folder>/venvs`. Unset, they go to the system's temp folder, or to `~/.cache/brain-tmp/pytest` when
that folder is the shared `/tmp` (the temp folders, above). The few scratch files the
engine itself, git and pip make still go to the system's temp folder. A short folder outside the user profile
(`C:\brain-tests` on Windows, say) keeps pip's paths in those venvs under Windows' length limit, and is one place to
exclude from an on-access antivirus scan: the tests write and delete tens of thousands of small files, and a scan of
each one slows the suite (about 10 % measured with pytest's temporary folders excluded). The engine never changes the
antivirus: the owner adds that exclusion by hand, if wanted, and the processes the tests start (git, bash, python) are
still scanned.

### A virtual clock and injected faults

Two variables let a test, or the owner in a terminal on a scratch home, play a date or a failure end to end through
the real command line, with no mock in the code under test (`brain.faults`, `wi-brain-fault-injection`):

- `BRAIN_NOW` sets the engine's « now » wherever a shared helper reads it: the stamps and log months of
  `brain.stateio`, the breaker windows of `brain.net`, `brain quiet`, and the `_now` helpers of the modules that keep
  one (the governor, the alerts, usage, the spool, the vault, the session archive, ...). A point in time freezes it
  (`2030-01-31`, midnight UTC; `2030-01-31T22:00:00Z`; a time without a zone is UTC); a shift moves the real clock,
  which keeps running (`+3d`, `-2h`, `+90m`, `+30s`, `+1w`). A call that still reads the system's clock directly is
  not moved: the shared helpers are the contract.
- `BRAIN_FAULT=<point>[@<glob>]:<kind>[,...]` injects a failure. `write` (every atomic write of `brain.stateio`):
  `disk-full` writes half of the temporary file then raises « No space left on device », leaving the file as it was;
  `killed` ends the process (exit 137) after the temporary file is synced and before it is moved, as a kill would.
  `read` (the loads of truth-local and foreign files): `corrupt` reads half of the file's bytes and a byte that is
  not UTF-8, so a truth-local file is set aside (moved whole beside itself: its bytes are never changed) and a
  foreign one refused. `net` (`brain.net`'s calls): `timeout` fails as a timeout without calling (never retried, the
  breaker opens), `refused` as a refused connection (retried, then the breaker opens). The glob narrows a fault to a
  file (its name or its whole path, `write@*/quota.json:disk-full`, `read@*/usage/*:corrupt`) or a service
  (`net@gitnexus:timeout`, `net@http:*:timeout`).

**A scratch home only.** On the real home a date would move for good what the engine keeps there: a clock years
ahead prunes the monthly logs it keeps, a breaker opened then stays open until that date, a quiet holds the
notifications as long. So both variables are honoured only when `BRAIN_HOME` names another folder than `~/.brain`
(`BRAIN_HOME=C:/brain-tests/home brain quiet --for 2h`, say); with the real home every command refuses to run (exit 2)
and says why, and a hook or a helper reads the real clock and injects nothing.

Each injected fault says so on stderr. A value the engine cannot read makes every command, a plugin's included,
refuse to run (exit 2) rather than play another failure than the one asked. The hermetic suite clears both and gives
each test its own `BRAIN_HOME`, so a test sets them itself:
`tests/test_faults.py` runs `brain quiet` in a subprocess with its clock in 2030, on a full disk and killed mid-write.

## Releasing

With research-graph, under the repo's single tag series: see the root README. `CHANGELOG.md` here is the command's.
A release moves `brain_version` in `src/brain/adapters/claude/hooks/common.sh` with `__version__` (the hooks' bash
fast paths stamp it on their events; `tests/test_selftime.py` checks the two agree). Which number moves is
[`docs/release.md`](../../docs/release.md)'s version policy: before 1.0 the middle one for a change an owner must act
on or a format that moves, the last for what needs nothing; `installer/release_check.py` (CI's `release-check`)
refuses a patch with a schema change or an `### Upgrade` step beyond the standard ones, an `### Upgrade` that leaves
out a standard step, a section with no theme, and a section of either CHANGELOG that repeats an entry an earlier one
released. A PR never edits a CHANGELOG: it writes its entry as a fragment, `changes/<item>.md` here (`changes/` at
the root for research-graph; the folders' READMEs), and the version PR compiles them with `installer/changelog.py
compile X.Y.Z --theme T --write`; `release-check` refuses a malformed fragment, a `## Unreleased` section and a standard
step two Upgrade fragments ask on every PR, and a fragment left uncompiled on a version PR; `release_check.py
--preview` (CI's advisory `release-preview`) says on every PR whether the next release would be a minor one (from a tag 1.0.0 on, a minor or a major). The CHANGELOGs are `merge=brain` in `.gitattributes`, a net for a
merge back from `release/X.Y`.

## License

The Business Source License 1.1, from version 0.2.2: `LICENSE` (its parameters at the top) and `NOTICE` (the credit to
keep). Its Additional Use Grant allows you to use, modify and run the brain command for your own work, as a person or
an organisation, and to reuse it in your own products, provided each product gives a visible credit to Brain and its
author in its documentation or its about screen (`NOTICE` gives a credit line) and the `NOTICE` file is kept with every
copy you distribute. Offering it to third parties as a hosted or managed service needs a commercial licence from the
licensor. Each version changes to the Apache License 2.0 four years after its release.

Versions 0.2.0 and 0.2.1 were released under the MIT License and stay under it. `research-graph`, the graph engine
this package depends on, stays under the MIT License (the repo's root `LICENSE`).
