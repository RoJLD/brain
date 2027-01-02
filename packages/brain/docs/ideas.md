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
  them (`brain ideas --prop scope=PROJECT` lists them). It is refused when that project is of a stricter class than the store ([classes.md](classes.md)). So is an idea filed in
  another project's store with `--store`, and one of a hosted project whose class floor is stricter than its host's
  store. A hosted project of the personal sphere without such a floor is not refused: its `backlog:` already puts its
  items there.
- **A public repository** never takes an idea, by `--from` neither: the refusal prints the command for the brain's own
  store (`--scope PROJECT`, which then accepts a project that has a store). The repository read is the one that holds
  the store.
- `--prop` refuses the props the commands write themselves: `idea`, `by`, `source`, `created`, `scope`, `was`,
  `deferred`, `dropped`.

## An item that was an idea all along

`brain idea add --from wi-a wi-b` prints what would change, `--write` applies it, all or none. The node keeps its id
and its words; what an idea does not have (its priority, size, milestone, what it waited on) goes to `props.was`. An
item without `props.idea` needs `--words`; `by` is the name at the head of its words (« Ada, 2030-01-02: ... »), else
`--by`. Refused: an item that is not `todo`, claimed, in a wave, with a pull request, that something open waits on, or
with an edge an idea cannot have. `brain idea promote ID --back` gives the item back, each edge whole (`was.edges`: its
type, its target, its props); a comment written on an edge's line is not kept. An edge linked again meanwhile is not
written twice, and `--back` is refused while the node has an edge the item could not have.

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
Putting an idea away or giving it up is refused while something open waits on it. So is a promotion or a merge when the
waiting item is already linked to what the idea became by an edge that does not wait (`supersedes`, `spawns`): a pair
holds one edge, so unlink that one first.

Every refusal comes before the first write. An error midway (a full disk) puts back the files the command wrote, except
one that another session wrote meanwhile: that one is left, and named.

## Reading

- `brain ideas` lists the open, active and put-away ones, each with who said it, its words and its question;
  `--status all` adds the decided ones, with what they became. One whose day came, or that waited on a node now done (another store's too), is
  marked « to look at again ». `--json` is the contract `ideas` (`schemas/ideas.schema.json`).
- **The page** `ideas_graph.md`, beside the board, holds the ideas of the stores at the same root. It is a file of the
  root's first project, so it leaves out any other project of the personal sphere, or of a stricter class than the page:
  `brain --project P ideas` lists those. `brain sync` and
  `brain ideas --write` write it, `brain check` names it when stale ([views.md](views.md)). A repository that merges its
  views with the merge driver adds `notes/ideas_graph.md merge=brain` to its `.gitattributes`.
- `brain check` warns of an idea put away or given up with no reason (the sentence `brain item close` records is one),
  of one promoted or folded that does not say into what (`promoted_to`, or a node that `supersedes` it), and counts
  those without their words. It fails on none of them.

An idea that was an item keeps its `wi-` id. It is no work item for all that: a session that starts on it takes no
claim, and two pull requests that name it are not two builds of one item.

Not built yet: the ideas of every repository at once (`--all`), and their tab in the cockpit.
