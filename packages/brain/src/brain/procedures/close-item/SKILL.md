---
name: close-item
description: Close a finished work item by the owner's definition of done - documented, tested and linked in the graph, merged and applied, ticked in the backlog, historised in the journal, session archived and worktree removed, memory updated. Use when an item, a PR or a fix asked in chat is finished, or when the user asks to close, finish, wrap up or tick an item.
argument-hint: "[item id, PR link or short description]"
---

# Close an item (definition of done)

The owner's rule (their rules for every project): an item is done only when it is documented, tested, linked in the project's graph, merged and applied,
ticked with its PR in the backlog, written up in the journal, its worktree removed and its session archived, and memory
updated when a durable fact changed. Walk the steps below in order for the item in `$ARGUMENTS` (or the item this
session worked on), check each one yourself, and do what is missing. Stop at the first step you cannot complete and
say why; the retro (step 2b) never stops the close.

## 0. Read the project's own procedure first

The `CLAUDE.md` of the repository the item belongs to wins over this skill. Read it and look for a closing
procedure, the backlog (graph, kanban, issue tracker, `TODO.md`), the journal and the production checkouts. Where it
says more or says otherwise, follow it. Then the project's addendum, when this skill's folder has one: a
`<project>.md` beside this file, the owner's own (it says which repositories it covers), read in full.

When the project has no backlog or no journal, say so in the report rather than inventing one.

Where the `brain` command serves the project, read its records through the read commands rather than its files (the
graph's YAML, the decision log, the journal, the generated views): `brain [--project P] item show <id>` (the item's
props in full, its edges both ways, the ADRs and specs behind it, the DDRs that name it; `--history` its changes),
`brain items` with filters (`--status`, `--priority`, `--wave`, `--milestone`, `--prop K=V`, `--text`),
`brain adr show <adr-id|rule-id>` (an ADR's text, or the ADRs that decide a rule), `brain spec show <spec-id>
--section N` (`--toc` its headings) and `brain journal last [N]`; each takes `--json`.

## 1. Documented, tested and linked

In the item's PR, every change of behaviour, command, option, configuration, setup or data updates the docs that
describe it: README, `docs/`, runbook, CHANGELOG of a released package, the script's own help. Read the PR diff
(`gh pr diff <n>`) and list what changed against what was documented. Missing documentation goes into the same PR
before merge, or a follow-up PR if it is already merged.

The same PR carries a test of the new behaviour wherever one can be written, and the graph links of what it
touches (the item, its spec and ADR, and code references for new modules). Missing ones are added the
same way.

A repo that holds `readme.yaml` has a generated README (`brain docs`): never edit its `README.md`, change
`readme.yaml` or the sources, then run `brain [--project P] docs render --write` in the PR's worktree (`--repo R --dir
<its worktree>` for another repo of the project) and `brain docs check` with the same options, exit 0, before the PR. A repo without `readme.yaml` is not
concerned.

Then the scout (rule R8): run `brain [--project P] audit --diff` in the PR's worktree (`--diff A..B` once merged).
Exit 1: fix each NEW and LEFT line in this PR, a catch-up test checking the behaviour the spec or ADR expects. DEFER
lines go to the debt item named (the line prints its `brain item add` when the item is missing). PENDING is not
asked. Exit 2: report why. Run it again until it exits 0. Its structure lines (`size.*`, `complexity.*`, `dep.adr`,
`shortcut.marker`, `symptom.cause`) are fixed the same way, or answered in the PR body, passed with `--pr-body FILE`:
a `Root cause:` line for a symptom fix, a `Justified: <unit>: <reason>` line for the others.

Then the impact, before the PR is opened: run `brain [--project P] impact --diff --markdown` in the PR's worktree
and append what it prints to the PR body's file (`gh pr create --body-file`, or `gh pr edit --body-file` when the PR
is open already): the checklist of what the change carries in the graph (the features whose status may change, the
docs to update, the ADRs and specs to re-read, the tests to run, the open items, the pinned decisions), each a task
the review ticks. A line that says the file level (no GitNexus) stays in it. Exit 2 (no base): say so in the body.

## 2. Merged and applied

- The PR is merged with `gh` after local verification (tests, linters), in dependency order for stacked branches,
  with no AI attribution in its commits or body. After merging the base into the branch, `brain merge-check` (where
  the `brain` command serves the project) says whether the resolution lost a line or a node of a fresh base. Check: `gh pr view <n> --json state,mergedAt,mergeCommit`.
- The generated views (the kanban, the roadmap, the decision queue, the audit, `FEATURES.md`, the graph's
  `_generated_*.yaml`) have one writer where the `brain` command serves the project: whoever merges. A lot's branch
  and PR carry none (`brain views --unstage` after `git add`, which `brain gate` does; `brain views --reset` before
  merging the base into the branch, then `brain refresh` for the branch's own checks), never « written right before
  the push »; but the decision stubs (`_generated_decisions.yaml`, a new ADR's node) are committed like data, which
  `--unstage` does. The merger, once its merges are done, runs `brain views --pr` once from any checkout of the repo: a
  worktree at the default branch's tip, `brain views --write --commit` there, its PR opened and merged at its head,
  written again from the new tip when a merge landed meanwhile (`brain ship --run` and `brain decision answer
  --captured` run it themselves after their merges). Until it runs, `brain check` on the default branch warns of the
  stale views (fails under `config.json` `views.strict`); a branch that still commits its views passes, the merge
  driver keeping one side. The runbook: the engine's `docs/views.md`.
- Applied: where the change runs somewhere (a production checkout, a scheduled task, an installed copy), that place
  is updated the project's way (for example `git pull --ff-only` in the production checkout, then the project's setup
  command) and checked on its next real run when there is one.
- New scheduled tasks or services, a repository's visibility, money, keys and accounts stay the owner's call: ask
  instead of applying those.

## 2b. Retro, before the item is ticked

The owner's lessons loop: a short retro at every item's close, made before step 3 ticks the item, so that a lesson
seen again in the item that fixes it is not taken for a regression of that fix. The retro never stops the close: when
one of its commands fails (the ledger does not know the item, the store's schema has no Lesson type yet), write
`Retro: skipped (<why>)` in the report and go on to step 3.

Where the `brain` command serves the project, run `brain [--project P] retro <id>`: it prints the friction signals of
the sessions that served the item (merges and conflicts, guard refusals, failed tests, waits, tokens against the
estimate, the owner's minutes, pushes to its PRs after they were opened) and the known lessons of the signals that
fired. Answer its five questions in a few lines and record them on the item:
`brain retro <id> --record --note "..." --note "..."`. Each new lesson becomes a node,
`brain lesson add les-<project>-<slug> --title ... --trigger ... --anti-pattern ... --check ... --signal <signal>
--from <id> --pr "<repo> #<n>"`, its signal the one it shows in (merges, guards, tests, waits, tokens, owner, rework),
so a later retro lists it, and its check in backticks when a command can tell it happened again; a known one seen
again is `brain lesson seen <les-id> --from <id>`, and one the net stopped before any harm (a guard refused the push, a
check failed first) is `brain lesson seen <les-id> --from <id> --caught`: a catch is the fix working, never a
regression. A lesson that recurs files its fix as an item proposal by itself, a script first, a rule last. A coordinator runs `brain retro --wave <W>` at each wave's end or hand-over, the deep
retro. In the same PR as the backlog change.

Then record what the item really cost: `brain [--project P] cost review <id> --record` writes its actual against the
recorded estimate and the brief's budget on the item (`props.cost_review`), beside its `props.size`, in the same PR
as the backlog change. Like the retro, it never stops the close: when it exits 1 (an id it does not know) or prints
`not recorded: <id>` (no session of the token ledger served the item yet), write `Cost review: skipped (<why>)` in
the report and go on.

## 3. Ticked in the backlog

Mark the item done where the project tracks its work, with the PR (repository and number) and the date and a
one-line outcome. New follow-ups become new items, not notes in the old one. Run the backlog's own regeneration and
check commands when it has them. In the same PR as the work when possible.
Where the `brain` command serves the project (a research_graph store registered in the brain's `projects.yaml`),
use it rather than editing the YAML. Once the PR is merged, one command ticks the item, writes the journal's line
(step 4) and removes the worktree and its branch (step 5). Read its plan, then write it:

```bash
brain close <id> --pr "<repo> #<n>" --outcome "..."
brain close <id> --pr "<repo> #<n>" --outcome "..." --write
```

With `--project P` before `close` for another project. It refuses a PR that is not merged, warns with the commands to
use when the checkout it would write in is the main one or a stale one, and makes neither the retro (step 2b) nor the
leftovers below. By hand only where it does not apply: an item ticked in the work's own PR before the merge (`brain
[--project P] item close <id> --pr "<repo> #<n>" --outcome "..."`, then step 4; `brain close` after the merge then
does what is left), or an item that no PR closes (`--evidence`, below). Then `brain refresh`.

The item's definition of done is the generic sentence plus the clauses of its typologies (`brain
item clauses <id>` lists them, from the item's `props.typology` or, without one, the registry entry's
`lifecycle.typologies` when the store is the project's own): a code item takes the software clauses (a PR, a test,
the docs in the same PR, the scout, the worktree) and closes with `--pr`; an item of another kind closes with
`--evidence "<a render id, a document's version, a DDR>"` instead.

**Leftovers, each named by a node** (format `leftovers/v1`). Whatever this item leaves (not done, a follow-up, a trap
met, a gesture of the owner) becomes a node before the report, never prose only: an item (`brain item add`), a prop
on one (`props.external_blocker`, `props.open`), a lesson (`brain lesson add` or `seen`) or a DDR (`brain decision
ask`). When the brief gave a shared notes folder, the session's note there ends with a `## Left` section, one line per
point, its id first, or the single line `none`:

```markdown
## Left
- wi-x-csv-export: the CSV export, not started
- wi-x-ui-page props.external_blocker: waits on the owner's install
- les-x-merge-renumber: the ADR number taken twice at merge
- now: the coordinator relays the renamed staging folder before the archive
```

A `now` point is the coordinator's to handle before it archives the session; it ticks it then (`- [x] now: ...`).
`brain leftovers check <note>` exits 0 once every point of the note's Left, Not done, Follow-up and For whoever
continues sections names an existing node, is `now` or `none` (`--draft` prints a `brain item add` to review for each
one that does not).

## 4. Historised

Add one dated entry to the project's journal (append-only: never edit a past entry): item ids, PR links, outcome,
what comes next. One entry per working day may group several items.
`brain close --write` (step 3) has written the item's line: add only what it cannot know, what comes next first.
With the `brain` command: `brain journal last` shows the day's entry so far, `brain [--project P] journal add "line"`
adds lines to it, and `--title "..."` starts the day's first entry when nothing was closed by the command.

## 5. Session archived, worktree removed

A finished session archives itself or is archived at once: nothing else closes it (a session left open after its
merge holds a worktree, a lease and the owner's attention). The owner's standing authorization stands for their yes:
nobody asks it again.

- **The session that merges its own PR archives itself** once its after-merge steps are done: the main checkout
  pulled (step 2), the backlog ticked and the journal note written (steps 3 and 4), memory (step 6) and its report
  given. The archive is its last act, after the report.
- **A coordinator archives its children** as soon as a child's report says its PR is merged and verified, or once
  the coordinator itself has verified and merged the child's branch, without asking the owner again.
- **Never** a session with uncommitted changes or with unmerged or unverified work, the merging session itself
  included: it is finished first, or its report says what is left. **Never another session that is running
  (mid-turn)**: a coordinator waits for its child's turn to end. The self-archive is the one mid-turn archive allowed:
  the merging session makes it as the final tool call of its turn, nothing after it. **Never a session that waits on
  the owner**: a question with no answer from them (its wrap-up's ask, a question tool, a closing question; `brain
  queue` lists them), a proposal card not taken, a pending DDR it asked. Relay the question to the owner and detach it
  rather than archive it; with config.json `guards.archive_waits` on, the guard refuses that archive and says why.
- **Never a session whose leftovers are named by no node**: before archiving a child, the coordinator runs `brain
  leftovers check --session <its app id>` (or `brain leftovers sweep` over its whole notes folder), files each point
  it lists (step 3's leftovers) and names the id in the point, handles each `now` point and ticks it. With config.json
  `guards.archive_leftovers` at `refuse` (or `ask`), the guard refuses that archive (or asks the owner's card) and
  names the points.
- **No background task left**: stop the session's background tasks (TaskStop) before its cleanup deletes their
  logs or venvs, and before the archive: the app refuses to archive a session with live work, and a background wait
  whose log is gone never ends on its own (wave 0.3.2). A background wait has a deadline and exits when its file or
  process is gone (`timeout`, `kill -0 $pid || exit 1`, `[ -e run.log ] || exit 1`); the waithint hook names one
  that has none.
- **The tools**: in the Claude desktop app, its session-management archive tool; elsewhere, tell the owner which
  session to archive.
- **The token-free net**: the owner's app setting `auto_archive_inactive_days = 7` (Claude desktop app, Settings,
  Claude Code) archives a session inactive for 7 days, never a running one or one with uncommitted changes. The owner
  sets it; no session changes the app's settings. It catches what this step forgets; it is no reason to skip it.
- Remove the item's git worktree and local branch with the `brain` command, never by hand:
  `brain [--project P] close <id> --pr "<repo> #<n>" --write` once the PR is merged removes the PR's head branch and
  the worktrees on it (the PR's merge stands for tidy's idle rule; links into a production checkout unlinked first;
  never `--force`, `-D`, an unmerged branch, a dirty, locked or leased worktree, nor one holding files git ignores
  and would delete with it, such as a `.env`: named; a squash or rebase merge is judged by the PR's head commit). It
  keeps the worktree the shell stands in and names the `cd` out of it: run it from the main checkout. Its output
  says why anything stays; report that line instead of forcing. Without the `brain` command: `git worktree remove
  <path>` without `--force`, then `git branch -d <branch>`.
- **The item's claim goes with the merge** (claims on: a second seat, config.json `coordination.claims`): the same
  `brain close ... --write`, run from the main checkout once the item's close is merged and pulled, releases it, any
  seat's, and the merger (`brain ship --run`) releases the claims of the items a merge closed. Its lines are not
  failures to fix: `claim: kept ... still open` waits for the close to reach main (run it again then), `claim: kept
  ... after the merge` is new work; `claim: not released` stops nothing: report it; the lease, or `brain claim <id>
  --break` once it has run out, ends the claim.
- **The coordinator's archive step**: right after archiving a child, the coordinator runs `brain [--project P] tidy
  --apply` on each repo the child worked in (its `--all` when they span projects): the child's own worktree, leased
  until its archive, goes then; it keeps a worktree holding files git ignores (a `.env`, local data), names them and
  says `--include-ignored` would remove them with it: that flag is the owner's call or follows a look at the files,
  never a default. `brain refresh` applies the same merged-and-clean part on its own while `config.json` `tidy.auto`
  is on (the default), so a coordinator that forgot leaves it to the next refresh, never to the owner.

## 6. Memory

Update Claude's memory only when a durable fact changed (a host, a version, a path, what waits on the owner), not for
what the repository or its history already records.

## Report

Its first line is the leftovers' line, `brain leftovers line <note>` (`Left: wi-a, wi-b props.external_blocker, now
(1)`, or `Left: none`): a coordinator is relayed the first 400 characters of a report, so the ids come first. Then
end with one line per step - done, already done, not applicable (why) or blocked (what is missing) - a line
`Scout: audit --diff exit N, M fixed, K deferred`, a line `Retro: friction N, lessons added or seen`
(or `Retro: skipped (<why>)`), and the links: PR, journal entry, backlog item. Then, when this session merged its own
PR, it archives itself (step 5): the report is its last message.
