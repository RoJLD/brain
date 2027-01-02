# The whole backlog: `brain next --all`

(`wi-brain-next-all`, `wi-brain-dependency-ready-alert`; the code is `brain/backlog.py` (the table and the order),
`brain/chain.py` (what an item waits on and what it frees), `brain/releasedeps.py` (the gate of the pinned release)
and `brain/ready.py` (the items that just became free).)

`brain next` answers for one project and its current wave. `brain next --all` answers for every project of the
registry, and ranks the open items of all of them by size and effect, at zero token. It reads the stores' files and git, and
writes nothing.

```
brain next --all                     # the table, then the first 5 items to take of each group
brain next --all --top 20 --explain  # 20 of each, with the parts of its place
brain next --scope acme              # the same for a node of the scope tree and what is under it (brain scopes)
brain next --all --json              # every item in order, for a program
```

## The table

One row per project: its open wave (the lowest release not closed), its open items by state, and the first ones to
take (its wave's when it has one, else its frontier's). An item has one state, the first that holds:

| State | When |
|---|---|
| `doing` | its status says so |
| `blocked` | a prerequisite is not met, or its status is `blocked` with nothing waiting on the owner |
| `waiting` | it waits on the owner: `props.open`, `props.external_blocker`, a pending decision |
| `claimed` | another worker holds it (`brain claims`) |
| `startable` | none of these |

Counts that are not known are shown « - » (`null` in the JSON), never 0:

- **A hosted project** has no store of its own, or an empty one: its items live in another project's store and name it
  by their `props.repo` (else `props.where`): its id, one of its aliases or its folder. Its row counts them and says
  where they live. With no item that names it, open or closed, its counts are unknown.
- **A read-only project** (`access: read`) and a tenant mount have a row, and nothing is read there.
- **A store that does not parse**, or a folder missing on this machine: the row says why, the others are read. An item
  another store holds for that project stays in its `hosted`, and is never shown as its whole backlog.

The totals count an item once, whatever rows show it. A project with an open wave counts its items merged and not yet
closed as done, as `brain next` does, but those that still hold work and the life items, which only their owner closes:
they stay open.

## The order

The open items, in a wave or in none, are cut in four groups, read in this order:

| Group | What it holds | `group` |
|---|---|---|
| Small, large effect | size S and a high effect | `small` |
| Medium, large effect | size M and a high effect | `medium` |
| Large, one at a time | size L or XL and a high effect | `large` |
| Everything else | no high effect, any size | `rest` |

**A high effect** is the owner's P0 or P1, or a P2 that frees 5 open items or more. A P3 never has one, whatever it
frees: its priority says so. An item without a size counts as M and is marked `unsized`.

**What an item frees** is the open items that wait on it, directly or through others, in every store, each counted
once. It is compared by band first: `large` (5 or more), `some` (1 to 4), `none`.

Inside the first three groups: a confirmed priority before a proposed one, then the priority, then the owner's explicit
`props.order`, then the band, then the exact count, then the id. Inside the last one: the priority (confirmed before
proposed, none last), the owner's order, the band, the size (the smaller first), how many of the freed items are P0 or
P1, the exact count, the id.

The thresholds are in one place, `brain.backlog` (`BANDS`, `HIGH`, `BY_EFFECT`, `GROUPS`), with the reason of each.

The text lists, by group, the first 5 items one can act on (`--top N`): the startable ones, and those that wait on the
owner, marked. What is in progress, blocked or claimed keeps its place in the order: the text counts it, `--json` lists
it. The order does not age (`brain next`'s rank does, `brain.ageing`).

## A prerequisite is met where it lives

- **In another store**: `brain next`, `brain next --all`, `brain wave plan`, `brain brief` and the cockpit's Tree (the
  Milestones tab) read the prerequisite in the store that holds it. A done item of another project no longer reads as
  unmet.
- **In the engine**: an engine item closes at its merge, but a brain runs the release its `config.json` pins
  (`engine.pin`). So a done item whose `props.pr` names a pull request of `engine.repo` that the pinned tag does not
  hold is not met yet: the row says « after wi-x (merged in brain #470, not in the pinned release) ». It is read from
  git in the engine's clone, with no network. A pull request the clone names nowhere counts as not released when its
  number is above all those the tag holds or its item closed after the tag's day, so a clone that was not fetched does
  not free an item early.
- **An engine item that waits on another engine item is free at the merge**: it builds on the default branch. An item
  says it is the engine's by its `props.repo` (every repo it names), else by the start of its `props.where`. An item
  that says neither waits for the release.

Without a pin or an `engine.repo` the gate is off and a done item is met. With both and no clone on this machine, or
when git fails, the gate holds nothing, and `brain next`, `brain next --all`, `brain wave plan` and `brain brief` say so
in a line, the Tree in its heading. The Tree reads them again when the project's own files change.
`brain wave plan` marks the lot of an item that waits for a release (« Lots that wait »; `--json`: `unreleased`,
`gate`).

## Ready: what just became free

An item is announced while the last of its prerequisites was met in the last 3 days (`brain.ready.READY_DAYS`), in a
wave or in none:

- `brain next` and `brain next --all` end with the list (`--json`: `ready`);
- the alerts pass (`brain alerts`, source `ready`, key `ready:<item>`) carries it at level info: shown, never sent
  unless the project routes info, or raises it with `alerts: levels: {ready: ...}`. Never with `--quick`. A store or
  the releases it could not read are one alert of the brain's own project, `ready:not-read`.

The day is the latest one a prerequisite was met: its `props.done` or `props.reached`, or the day the brain pinned the
release that holds it, when that is later. A prerequisite without a day is passed over, and an item none of whose
prerequisites has one is not announced. Neither is an item created after that day: it was born free.

## The waves, by project and compiled

Each project with a store of its own plans its own waves there: `brain --project P wave propose`, `wave add X.Y.Z` (its
first one names its release), `item link ID part_of wave-s1`, `wave plan`, `wave check`, `wave close`, `forecast`. Two
projects may both have a `wave-s1`: a wave belongs to its store. A project hosted in another's store (`backlog:` in
the registry) plans its slice in lots (`wave plan --open`); its waves stay its host's.

Above them nothing is planned. Under the table, « Waves by scope » adds up the open waves found below each node of the
scope tree: everything (`global`), a folder such as all the apps, or one app with its sub-projects. It is computed at
each read from the projects' own waves, so it cannot drift from them, and an item counts once at each node:

```
Waves by scope (computed from the projects' own, each item once):
  global  2 of 9 project(s) in a wave: 3 of 11 item(s) done, 8 open; 74 open item(s) in all (1 project(s) with no known count)
  acme    1 of 3 project(s) in a wave: 1 of 4 item(s) done, 3 open; 20 open item(s) in all
```

`brain next --scope acme` gives one node, with each project's own wave in the table. The section is left out while no
project has an open wave; the JSON always carries the rows.

## The JSON: `next-all/v1`

`brain next --all --json` and `--scope REF --json` print one document:

| Key | What it holds |
|---|---|
| `v`, `format` | 1, `next-all/v1` |
| `scope`, `owner` | the node of the scope tree (`global` for `--all`), the owner's name |
| `projects` | a row per project, in the registry's order: `project`, `kind` (`project`), `parent`, `title`, `access` (`write`, `read`, `mount`), `found`, `wave` (`id`, `release`, `items`, `open`, `done`, or null), `open`, then the five states, `next` (ids), `hosted` (each `project`, `store`, `items`, `by`), `note` |
| `scopes` | a row per node of the scope that has a project below it, the scope's own first, in the tree's order: `scope` (its id, `global` at the root), `parent`, `title`, `projects` (how many, itself when it is one), `unread` (those whose counts are not known), `waves` (`projects` with an open wave, then the `items`, `open` and `done` of those waves), `open` and the five states, each item once (null when nothing is known below) |
| `totals` | `projects`, `open` and the five states, each item once |
| `backlog` | every open item of the scope, in order: `rank`, `group`, `id`, `project` (whose store holds it), `for` (the projects it is hosted for), `title`, `state`, `status`, `priority`, `proposed`, `order`, `effect`, `frees`, `frees_high`, `size`, `wave`, `after`, `unreleased`, `waits_on_owner`, `claim`, `explain` |
| `ready` | the items just freed: `id`, `title`, `priority`, `day`, `met`, `project` |
| `gate` | `state` (`off`, `read`, `unreadable`), `pin`, `repo`, `pending` (the pull requests merged and not released), `error` |
| `errors` | what could not be read, one line each |

Its keys are declared once (`brain.backlog.KEYS`) and locked as the contract `next-all` ([formats.md](formats.md)). An
additive key keeps `v` 1; a rename, a removal, a retype or a state that changes meaning is `v` 2. **A reader ignores a
key it does not know, and skips a row whose `kind` it does not know**. The rows that add up others are under `scopes`, never
among `projects`, so a project has one row.
