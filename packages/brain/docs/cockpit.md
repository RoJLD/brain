# The cockpit: scope, search, saved views, several brains

What surrounds the cockpit's panels (`brain tui`). The views themselves are in [cockpit-boards.md](cockpit-boards.md).
Zero token, and nothing of a graph is written from here.

## The scope: a project, or everything a node holds

`p` opens the scope tree, Global at its root, with each node's type and its counts added up: open items, P0 and P1,
decisions to take, alerts, and the cost of the last 7 days at API prices. Enter shows a node, a project or a container with
all it holds. Arrows fold, `/` filters, `h` shows the archived nodes, `i` says what a node is. The header's breadcrumb opens
any node above the one shown. `brain scopes --counts` prints the same tree.

- A project counts once, under its own place. A shortcut (`also_under`) is an arrow, and counts nothing.
- `+` prepares the lines that declare a new container, and copies them. The cockpit never writes `scopes.yaml`: it changes
  on a branch, like the brain's other files.
- A scope remembered from the last launch follows its node: renamed, it opens under its new id; archived, its nearest living
  ancestor opens, and the cockpit says so.
- A brain without `scopes.yaml` keeps the list of its projects.

## Search: one bar per panel, one search for everything

`/` goes to the bar of the panel that has the focus. It takes words (every one must be in the row) and tokens:

| Written | Kept |
|---|---|
| `kind:decision`, `kind:dec,act` | the rows whose field starts with that value, or one of them |
| `-cat:keys` | the rows that are not |
| `age:>7`, `unblocks:>=3`, `age:<2h` | a number (days for an age), or a time since (`m`, `h`, `d`) for the sessions, whose ages alone take a unit |
| `p:P0-P1`, `ms:none` | a priority or a range of them; no value |
| `is:blocking` | a mark of the queue's entries |
| `"two words"` | both, side by side |

Chips beside the bar write these tokens for you. Each panel keeps its own query, also at the next launch. An empty panel
says which part of the query hides everything. Escape clears the bar, `i` lists a panel's fields. A token stands in for the
panel's own filter of the same field. `--search 'queue:kind:decision'` sets one panel's, `--search TEXT` every panel's.

`ctrl+p` searches everywhere: every record of every panel, with the same words and tokens; Enter opens its detail.

## Saved views

A view names a scope, a tab and its view, and each panel's sort, filters, query and columns. Open it from `ctrl+p`, or with
`brain tui --view triage` (also with `--once`; with `--tab`, `--view` names a view of that tab, as before).

```yaml
# cockpit-views.yaml, beside config.json
v: 1
views:
  triage:
    title: What to decide first
    scope: acme
    tab: queue
    view: list
    panels:  {queue: {sort: score}}
    queries: {queue: "is:blocking age:>7"}
```

« Save this view » in the palette keeps what is on screen as a **draft**, on this machine, and copies its lines. To share it
with your other machines, paste them in the brain's file, on a branch; the brain's file wins over a draft of the same name.
What a view does not name stays as it is. A key this engine does not know is left out, and said.

`icebox` is there without a file: the items and ideas put aside, those that open work waits on first, each with what would
bring it back.

## Several brains

A member of several brains sees the others beside their own in the selector:

```
brain tui --brain ~/team-brain=ada      # its folder, and your id in its members.yaml
```

The list is kept in `tui.json` (`settings.brains`). One brain is shown at a time, in a process whose environment names that
brain alone: nothing of one is read for the other (your digests, forecasts, alerts, runs and audits neither, when a project
has the same name in both), and a brain without its own `projects.yaml` is not opened. Its line says the highest grade `members.yaml` grants you there
(`brain access`), or « read only ». No action runs for another brain: the detail shows the exact command, to run from
a terminal of that brain. The dependency probes its config declares are not run and its projects' plugins are not loaded.
What you choose or measure there is not kept: « Save this view » only copies its lines. A tenant mounted in your scope tree stays opaque: only a
path you give here is opened.

## What a tab and a row say of their state

- A tab: its count, `x` when one of its reads failed or a source did not answer, `-` while it was never probed.
- A session: `waiting` when its turn ended and a background task of its own still runs; `drain` for a master past 80 % of
  its budget, which starts nothing new and hands over.
- The live resources (`9` twice): the brain commands and test runs whose parent process ended, and each machine's last news
  with its age.
- The milestones' card: the last forecast's date as `brain forecast` shows it, a p10 to p90 range; the median only once the
  forecast is calibrated, and no date beyond six weeks.

## A pack's views come first

A pack of `packs.yaml` may name views, which a project that takes the pack gets first on its overview and in `brain resume`:

```yaml
packs:
  compliance:
    typologies: [compliance]
    views: [milestones:pert, queue, triage]     # a tab, a view of it, or a saved view
```

`brain workspace explain` says which pack each came from.

## When each thing is read

| Source | Every |
|---|---|
| The graph, the sessions, the forecast | 2 s (`--refresh`), only the files that changed |
| The stacks and the code index | a fifth of `--probe` (1 min) |
| The alerts, the denied calls, the machine | `--probe` (5 min) |
| The audit | three times `--probe` (15 min) |
| The digest | when a journal or the written digest changes |

`r` reads everything. A scope picked during a probe, or leaving the cockpit, stops it between two projects. A read that
fails is said in its own panel, beside what was measured, until it is read again at its next turn (a digest: at the alerts').
What the last cockpit measured shows at
once at the next launch, with its age (« kept, 6 days ago ») on the header, the cards and each panel, then is measured again. `brain status` reads the last audit while no commit came, the
graph, the project's registry entry and the engine are the same and it is under a day old, and says its time; `--fresh` measures it.
