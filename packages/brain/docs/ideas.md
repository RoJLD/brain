# The ideas

What comes before a work item, a spec or a project: an idea, a thesis, the first lines of anything. It is a node of
type `Idea` in its project's own graph, at zero token, with the words as they were said. Nothing is lost while it is
not decided, and nothing counts it as work (`brain idea`, `brain ideas`; engine: `brain.ideas`).

## The layer

```bash
research_graph --store notes/graph layers add ideas --write       # a store without it
research_graph --store notes/graph layers upgrade ideas --write   # a store at version 1: promote and merge need 2
```

Nothing changes for a store without the layer: no page, no check.

| Status | Means | Set by |
|---|---|---|
| `open` | to triage | `brain idea add` |
| `active` | being thought through | `brain item set ID status=active` |
| `promoted` | it became another node, named by a `promoted_to` edge | `brain idea promote` |
| `superseded` | folded into another node, same edge | `brain idea merge` |
| `deferred` | put away: `props.deferred {since, by, why, thaw_when, review_by}` | `brain idea defer` |
| `dropped` | given up: `props.dropped {at, by, why}` | `brain idea drop` |
| `validated` | an older word for promoted, kept where a store uses it | no command |

`brain item set ID status=open` takes an idea that was put away back to the triage.

## Filing one

```bash
brain idea add "A map of the quiet cafes" --words "what if we listed the cafes where one can read?" --by Ada
brain idea add "Kettles drift" --words "they all seem to drift by a degree" --by Ada --source note:lab-book \
  --prop open="is one degree enough to matter?"
brain --project shop idea add "A till that prints nothing" --words "no more receipts" --by Ada
```

- `--words` and `--by` are required: an idea without its words is a title nobody can judge later.
- `props.open` is a question: an open or active idea that holds one is in the decision queue (`brain queue`). Without
  one, an idea never enters the queue.
- **A hosted project** (`backlog:` in the registry) has its ideas where its items are, in its host's store. The command
  writes the props its filter asks for (the first branch of an `any`, every branch of an `all`), and refuses an idea
  the filter would not keep.
- **A project with no store at all** has its ideas in another one's: `--scope PROJECT`, run in the store that takes
  them (`brain ideas --prop scope=PROJECT` lists them). It is refused when that project is of a stricter class than the store ([classes.md](classes.md)).
- **A public repository** never takes an idea: the refusal prints the command for the brain's own store.

## An item that was an idea all along

`brain idea add --from wi-a wi-b` prints what would change, `--write` applies it, all or none. The node keeps its id
and its words; what an idea does not have (its priority, size, milestone, what it waited on) goes to `props.was`. An
item without `props.idea` needs `--words`; `by` is the name at the head of its words (« Ada, 2030-01-02: ... »), else
`--by`. Refused: an item that is not `todo`, claimed, in a wave, with a pull request, that something open waits on, or
with an edge an idea cannot have. `brain idea promote ID --back` gives the item back.

## Deciding

| Command | What it writes |
|---|---|
| `brain idea promote ID --new wi-x` | a work item here, with the idea's words, and the `promoted_to` edge |
| `brain idea promote ID --to X` | the edge to a node that exists: an item, a spec, an experiment, another store's too |
| `brain idea merge ID --into X` | the edge, and the idea's words on X as `extended_<date>` |
| `brain idea defer ID --why W [--thaw-when ID\|DATE] [--until DATE]` | the reason, and what brings it back |
| `brain idea drop ID --why W` | the reason |

**What waited on the idea is never lost.** An item that depends on an idea waits until it is decided. On a promotion or
a merge, the edges that named the idea (`depends_on`, `gated_by`, a lesson's `led_to`) name what it became. A spec is
active while the work goes on, so an item that waited is pointed at the item that builds it: `--dependents wi-x`,
refused without it. An edge held by another store is not written from here: the command prints the line to run there.
Putting an idea away or giving it up is refused while something open waits on it. A command that is refused midway
leaves every file as it was.

## Reading

- `brain ideas` lists the open, active and put-away ones, each with who said it, its words and its question;
  `--status all` adds the decided ones, with what they became. One whose day came, or that waited on a node now done, is
  marked « to look at again ». `--json` is the contract `ideas` (`schemas/ideas.schema.json`).
- **The page** `ideas_graph.md`, beside the board, holds the ideas of every store at the same root. `brain sync` and
  `brain ideas --write` write it, `brain check` names it when stale ([views.md](views.md)). A repository that merges its
  views with the merge driver adds `notes/ideas_graph.md merge=brain` to its `.gitattributes`.
- `brain check` refuses an idea put away or given up with no reason, or promoted into nothing (a warning for one that
  has neither `created` nor `by`: it is older than these commands), and counts those without their words.

An idea that was an item keeps its `wi-` id. It is no work item for all that: a session that starts on it takes no
claim, and two pull requests that name it are not two builds of one item.

## Every project at once

`brain ideas --all` lists the ideas of every registered project, `--scope REF` those of a node's subtree in the scope
tree (`brain scopes`). Nothing is written and no page is made of it. `--status`, `--prop` and `--json` work as on
one project; the JSON adds `projects`, what each one gave, and `left_out`.

- **An idea is listed once**: a hosted project's under its own name, not its host's.
- **What was not read is said on the last lines**: the projects not on this machine, those with no graph here, those
  whose store has no ideas layer, and a store that cannot be read, with its error
  (eight names a line, all of them in `--json`). The others are still listed.
- **An agent's session is not shown the personal sphere**: neither its projects, nor their ideas in another project's
  store. It is told how many, never which. The owner's own terminal shows everything.

**In the cockpit** (`brain tui`), the tab `5` holds the same list for the scope on screen. It opens on the ideas still to
decide; the filter `to triage` keeps the open ones and those put away whose day came (« look again »), and its count is
the one beside the tab's name. Enter shows an idea's words, its question, what it became or why it waits, and the
commands that decide on it: the cockpit itself writes nothing.
