# Lessons: the registry and the loop

The brain keeps what finished work taught as nodes of the project's graph, and asks for them at every item's close.
Everything here runs at zero token: the commands read the graph, the token ledger (`brain usage`), the guards ledger
and the action records under `$BRAIN_HOME/ledger`.

## The Lesson node

A Lesson lives in `nodes/lessons.yaml` of the project's graph store, its edges in `edges/lessons.yaml`. The schema
(`brain init`'s default, or a store's own `schema.yaml`) declares the type, its statuses and the props it requires. A
store made before 0.2.5 has none: add the lines below to its `schema.yaml` in a PR of its own; until then
`brain lesson add` says so, and the close-item retro is skipped with one line, never stopping the close:

```yaml
node_types: [..., Lesson]
edge_types: [..., learned_from, enforced_by, led_to]
statuses: [..., open, enforced, resolved, regressed, archived]
layers:
  lessons: [Lesson]
status_by_type:
  Lesson: [open, enforced, resolved, regressed, archived]
required_props:
  Lesson: [trigger, anti_pattern, check]
```

`required_props` is research-graph's: `research_graph check` refuses a node of that type without each prop, or with
it empty.

| prop | what it says |
|---|---|
| `trigger` | the situation the lesson applies to |
| `anti_pattern` | what went wrong |
| `check` | how one tells it happened again: a command in backticks when one can, a test, a guard's refusal |
| `severity` | high, medium (default) or low; a high one turns into a proposal at its first occurrence |
| `signal` | the friction signal it shows in: merges, guards, tests, waits, tokens, owner, rework, other |
| `prs` | the PRs it was seen in (`my-brain #185, #194`) |
| `rule` | an iron rule of a repo it restates (`Σ-NAME`) |
| `seen`, `learned`, `last_seen` | how many times, the first and the last day |
| `caught`, `last_caught` | how many times the net stopped it before any harm (`seen --caught`), the last day |
| `settled`, `settled_by`, `settled_why` | the day its cause was dealt with (`settle`), the nodes or PR that show it, the reason |
| `why_not_script` | for a lesson no script can check: why |

Its edges: `learned_from` the item, ADR, DDR or session it came from; `enforced_by` the hook, test or workflow that
checks it; `led_to` the item that fixes it, or the idea of its fix (the `ideas` layer): an idea that became something else is
read through what it became, and one put away or given up carries no fix. Its status: `open` (nothing checks it), `enforced` (something does),
`resolved` (the fix made it impossible), `regressed` (it recurred after a fix), `archived`.

## Commands

```bash
brain lesson add les-brain-stale-main --title "Merge resolution against a stale main" \
  --trigger "merging main into a branch while other PRs land" \
  --anti-pattern "the resolution used the local main and dropped a merged item" \
  --check '`git diff origin/main -- notes/journal.md` removes no line of another PR' \
  --signal merges --from wi-brain-generated-merge --pr "my-brain #185, #194"
brain lesson seen les-brain-stale-main --from wi-brain-other --pr "my-brain #230"
brain lesson seen les-brain-stale-main --from wi-brain-other --caught   # the guard refused it first
brain lesson settle les-brain-stale-main enforced --by hook-guards
brain lessons --follow
brain lesson rules --all
brain lint lessons [--propose]
brain retro wi-brain-other [--record --note "..."]
brain retro --wave F
brain retro --wave 0.3.2
```

- **Dedup.** `add` compares the new lesson's words (title, trigger, anti-pattern) with every known lesson's (the
  rules linter's measure: the Jaccard index of their content words, or the share of the shorter found in the other).
  Past 0.5 it refuses and names the close one: mark it `seen`, or pass `--new` for a lesson that only sounds alike.
- **Recurrence.** `seen` adds one occurrence, the PR, and a `learned_from` edge to a new node (one edge per node
  pair: a node the lesson already links keeps its edge). Seen in the work of the very item it led to, a lesson is not
  a regression of that fix. A lesson whose fix is already done (enforced, resolved, or an item it led to done) files
  nothing until it is seen again elsewhere. A lesson seen twice
  (once if severe) with no open item fixing it, or one that recurs after its fix (it was enforced or resolved, or an
  item it led to is done; it turns regressed), files an item proposal: `wi-<slug>` for `les-<slug>`,
  `priority_proposed` P1, P2 or P3 by its severity, `led_to` from the lesson, the fix to choose in the order a script,
  a hook, a template, a rule last. An open item whose title is close to the lesson's (the same measure) is linked `led_to`
  instead of a new one. When a new one is filed, the three open items closest to it are printed (`brain.neighbours`, as
  `brain item add` does): that measure misses a twin said in other words. The ideation board (an Idea node instead of an item) will take this over once it exists.
- **A catch.** `seen --caught` says the net stopped it before any harm: a guard refused the push, a check failed
  before the merge. It counts `caught` and `last_caught` apart and leaves `seen` and `last_seen` alone. It never turns
  the lesson regressed and never files a proposal. A catch is the fix working (wi-brain-merge-stale-main-3: two
  refusals of the stale-merge guard, recorded as sightings, turned the lesson regressed and filed a third fix that
  had nothing left to fix). `--follow` prints the catches under the sightings.
- **Settled.** `settle` gives the status of a lesson whose cause is dealt with, never without what shows it: `enforced`
  names what checks it (`--by` a hook, a test, a workflow), `resolved` what fixed it (`--by` an item, or `--pr`),
  `archived` says why it no longer serves (`--reason`). An item given with `--by` is linked `led_to`, any other node
  `enforced_by`, in the place of a `learned_from` to the same node. An item alone does not make a lesson enforced, and
  a record (an ADR, a milestone, a session...) is refused: it tells of a fix. Hook nodes come with research-graph's
  `delivery` layer, Test and Workflow nodes with its `docs_tests` layer: a store with neither says `resolved` with the
  PR that brought the check.
  `settled_by` keeps what earlier settlings gave; `settled` and `settled_why` hold the last one, and the command prints
  the reason it replaces. If the lesson comes back, `seen` turns an enforced or resolved one regressed; an archived one
  stays archived.
- **The lineage.** `brain lessons --follow` prints each lesson, where it was learned, what it led to (the item, its
  status and PR), what enforces it and whether it recurred since its fix; then the friction per item by ISO week,
  from the retros recorded on the items. It should fall.
- **The iron rules.** `brain lesson rules` lists the rule ids (`Σ-NAME`, `Sigma-NAME`) cited in the tracked Markdown
  of each registered repo (`git ls-files`, nothing written), with the files and lines that cite them and the lessons
  whose `rule` names them. A repo without a checkout on this machine is listed as missing.
- **The linter.** `brain lint lessons`: an open or regressed lesson nothing enforces is a guard candidate when its
  check names a command (scripts before rules: a test, a hook or `brain check` can run it; `--propose` files its item
  when none is open), else a prose lesson that should say `why_not_script`.

## The retro

`brain retro ITEM` is the close-item procedure's retro step. The item's sessions are those `brain usage` credits to
it (the sessions that closed it, named its PRs, its id in their title or brief). It prints:

| line | from |
|---|---|
| merges | merge, rebase and pull commands, merge conflicts (the token ledger) |
| guards | the guards ledger's refusals in those sessions, by guard and check |
| tests | failed test runs (pytest, Pester, unittest, vitest, jest, tox, nox, `npm test` and its kin; never the shell's `test` or Test-Path), failing-command streaks |
| waits | time waiting for a message, compactions |
| tokens | the cost against the recorded estimate (else the backtest's), the context peak against the brief's budget |
| the owner | questions to the owner and the time until the answers |
| PRs | the item's PRs and the pushes to their branch after they were opened and before they merged (rework), the close procedure's own left out |

**The close procedure's own pushes are no rework** (`wi-brain-retro-own-pushes`). In a PR of the repo that holds the
item's store, a push whose every commit touches only the project's stores and journals (a journal's fragments
included) records the close: the item ticked, the retro, a lesson. It is left out, so an item with no rework shows 0.
Every other push counts: a mixed commit, a merge of main, an empty commit made to run the CI again, a decision log, a
forced push that takes commits away, and any push whose commits this checkout does not hold. A PR that is itself about the records (a backlog edit) is judged by
the same paths: its review fixes are left out too.

Its friction points are the conflicts, guard refusals, failed test runs, failing streaks, rework pushes and
compactions, plus one when the cost is over its estimate by more than x1.5. The known lessons of the signals that
fired come next, then five questions: what cost the most, what a script, a hook or a template would have
prevented, what to keep, a lesson for the registry or a known one seen again, what to change in the next brief.
`--record` writes `props.retro` on the item (`2026-11-03 friction=9 merges=11 conflicts=4 ...`) and the `--note`
lines in `props.retro_notes`.

`brain wave retro WAVE` measures the wave itself from git and the graph (rounds per PR by class, hot files, ADR
renumbers, predicted surfaces, stale items, decisions not applied; [wave-retro.md](wave-retro.md)); a lesson whose
`props.retro_check` names one of its thresholds is listed when that threshold is crossed, and marked seen again with
`--seen`, once per wave.

`brain retro --wave W` is the coordinator's deep retro at a wave's end or hand-over: every item of the wave, with its
friction and signals, the totals, the items with no session yet, the retro notes recorded on them
(`props.retro_notes`) and the lessons learned from the wave's items. A numbered wave is named `X.Y.Z` or `wave-X.Y.Z`:
its items are those `part_of` it and those carried to it by `props.carried_to` (brain.waves), not those carried
out of it; an item whose free-text `props.wave` names the wave (a letter wave such as `F`, or `0.3.2, week of ...`)
counts too (wi-brain-retro-numbered-waves).
