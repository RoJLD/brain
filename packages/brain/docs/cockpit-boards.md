# The cockpit's boards: the views read only while they are shown

`brain tui` has more views than its first panels: the sessions' families, the queue as a tree, the lessons, the projects
and their links, the network of a milestone. Each is a **board**: one declaration in a `brain.board_*` module, drawn by
the Textual app, the text view and the JSON alike (`brain.boards`). Zero token, read-only.

| Tab (key) | View | What it shows | The same in text |
|---|---|---|---|
| Queue (`1`) | `tree` | each entry over the items and milestones it holds up; `g` by band or project | `brain queue --tree` |
| Sessions (`2`) | `tree` | each master over its children, and each session over the workflows it launched; `g` by project | `brain usage --by tree` for their cost over a period |
| Frontier (`3`) | `tree` | each startable item over what it frees, three steps deep | `brain next` for the one to take |
| Milestones (`4`) | `pert` | the open items of a milestone as a network: ranks, hours, float, the critical chain | `brain milestone pert` |
| Lessons (`6`) | `list`, `tree` | the lessons, recurrences first; what each came from, led to, and whether it came back | `brain lessons` |
| Projects (`P`) | `tree`, `links`, `portfolio` | the projects as a tree, the links between two projects with the edges behind each, the stage, gates and records of each | `brain scopes`, `brain workspace` |
| Health (`8`) | `tests` | the test modules, what each covers, the features without a test | `brain tests` |
| Resources (`9`) | `day` | the machine's CPU and memory over the day, its peaks and what ran then | `brain perf machine` |
| Settings (`,`) | `rules`, `requests` | the permission rules in force and where each comes from; the requests | `brain permissions show` |

`v` goes to a tab's next view. Each view prints with `brain tui --once --tab T --view V [--axis A]`, and with `--json` its
data; `--json` alone leaves the boards out, `--json --boards` reads them all.

## The keys of a tree

- arrows fold and unfold; what you folded stays folded across refreshes, and the cursor stays on its node;
- `g` is the tree's next axis, kept with the tab's view; `f` its filter; `/` the cockpit's search, which unfolds what it finds;
- Enter opens the node's detail; `x`, on a running workflow, asks its session to stop it, after the confirmation every
  action of the cockpit asks.

## The families and their workflows

A session is under the one that started it. A workflow is read from its own files, beside the transcript of the session
that launched it (`brain.workflowruns`): its agents done and live, its phases, its tokens, and what it wrote (commits,
pushes, PRs, merges, from the commands its agents ran). Each file is read from where the last read stopped. An agent
silent for 15 minutes is `stale`. A session whose turn ended while a background task of its own still runs is `waiting`.

## The links between projects

A link joins two projects when an edge of one's graph ends on a node of the other's, or when the registry says one was
split from the other. It is `declared` (written by a person or a command) or `derived` (from a generated file); Enter
lists the edges behind it. Nothing is guessed from a name. In an agent's session, the projects it may not see are left
out, and not counted.

## What if

`w` (or `S`) on the Milestones tab, or `brain forecast --project P --what-if CHANGE`, simulates the plan twice over the same
futures, as it is and with the changes, and gives each milestone's difference in days:

```
wi-demo-x=P0       the item takes that priority
wi-demo-x*0.5      its estimate is multiplied (0.1 to 10)
drop wi-demo-x     it is left out; drop ms-demo-y leaves out its open items
capacity*1.5       each day's work hours are multiplied
lanes+1            one more session in parallel, with its hours
```

Nothing is written: no item changes, and the last forecast stays as it was. Changes kept under a name live in
`<BRAIN_HOME>/tui.json` (`settings.scenarios`), and `--scenario NAME` runs them from a terminal. The forecast's limits hold:
at 300 futures a difference under a day is within its noise, and a milestone with an undated item has no difference.

## Adding a board

A `Table` (columns, sorts, filters, a detail), a `Tree` (nodes along one or more axes) or a `Page` (lines at a width), in a
module listed by `boards.load`, then a view of a tab in `cockpit.TABS`. Its `group` says when it is read again: `graph` (a
graph file changed), `tick` (every refresh) or `probe`. It is never read before a view shows it, and a read that fails
keeps the last content and says why.
