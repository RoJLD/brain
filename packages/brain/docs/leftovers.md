# What a note leaves, filed as items

(`wi-brain-lot-leftovers-harvest`, `wi-brain-report-followups`; the code is `brain/leftovers.py`, which reads and checks
a note, `brain/followups.py`, which makes items of its points, and `brain/itemtwins.py`, which looks for what says it
already.)

A lot ends with a report, and the report ends with what is left. `brain leftovers check` says which of its points no node
of the graph holds ([the README](../README.md), « A lot's leftovers »). `brain leftovers file` files them, so that a
coordinator types none of them again. Every example here is invented.

```bash
brain leftovers file lot-bench.md --pr acme/lab#12            # the plan: nothing is written
brain leftovers file lot-bench.md --pr acme/lab#12 --write    # one proposed item per new point
```

Run it in the checkout the items go to: a worktree of the planning repo, on a branch. It says so when it stands in the
main checkout. `brain item add` itself writes each item, in a file of its own where the store keeps one per item, with
the milestone it proposes as for any new item. No token is used.

## A point, and its item

```markdown
## Left
- `wi-lab-retry-lost` (P2, S: one branch and a test, D7): an upload cut by the network is never sent again. Seen on a
  train. Lead: keep it as failed.
```

| The item's | Comes from |
|---|---|
| id | the id the point starts with; without one, a slug of its title's first words, or the id `--take` gives |
| title | its first sentence, as written; it ends with the point's first line or paragraph at the latest, before a nested item |
| `props.detail` | the rest of its words, its nested items too |
| `props.priority_proposed`, its `_by` and `_reason` | the point's `P0` to `P3`, the lot, the reason after a colon. Never `props.priority`: that one is the owner's (`brain item priority`) |
| `props.size`, `props.size_reason` | `S`, `M`, `L` or `XL`, and the reason after a colon, else « no reason given in the report » |
| `props.module` | a module of the store's registry |
| `props.origin` | the lot (the note's name without its date), the note and its line, the pull request `--pr` names (with one note only) |

The fields stand in the brackets right after the id, bare before its colon (`wi-x-y, P2, S: ...`), in brackets that end a
sentence naming no other item nor pull request, or in a sentence of their own (`Size: M, one parser.`). A level the prose
speaks of (« the P0 lane ») or another item's is not the point's, and what is struck out is not read. A field given with
two values (`P1`, `P2`) is not kept. What a point does not give is left out, and the plan names it; an item without a
priority gets the score's proposal from `brain item add`, under the score's name. Any other prop is given afterwards
(`brain item set`).

The sections read are those of `brain leftovers check` (Left, Not done, Follow-up, For whoever continues), and « To file »,
« Reste », « À déposer », « À classer » and the like in French; a heading, a bold line alone or `Left:` alone on its line,
as a report sent by message has them. A nested item is a point of its own when it gives a priority, or starts with an id
and the point above does not, when the line above only introduces the list (« Two lows: »), or is ticked or a `now` line, and beside a nested item that
is one; else it is the detail of the point above. A code block or a comment is never read, wherever the comment opens: the
plan says which point had one.

## What waits, and why

The plan is made to be read, so in doubt a point waits. **Only a point that carries its own mark is ever written without a
choice: an id at its start, or a priority.** A bare one waits wherever it stands: it may be an item, a step of the work, or a
detail of what stands above it. And nothing is dropped unsaid: each point is shown with all its words and the headings it
stands under, and a line of a left section that no point holds is `unread`.

The plan gives each point a state:

| State | The point | To go on |
|---|---|---|
| `new` | will be written by `--write` | nothing, or `--skip` it |
| `waits` | may double something, or may be no item | `--take ID`, `--take ID=wi-another-id`, or `--skip ID` |
| `named` | is about a node that exists: its own words are shown, with the node | nothing; on a closed node it is left nowhere: `--skip` it, or start it with an id of its own |
| `now` | is for the coordinator to handle before the archive, not ticked yet | handle it, tick it |
| `intro` | only introduces the list under it | nothing: its words are shown |
| `broken` | cannot be filed as written: two ids in one point, an id misspelt, no sentence, a prop of a node that is not there | change the note |
| `handled` | is ticked, or says that nothing is left; only counted, but for a heading with nothing else under it | nothing |
| `unread` | is no point the command reads: an id no node holds inside another point or outside the sections, a priority given there, `Left: some text` on one line, a line that no point holds, a heading with nothing under it, a code block or a comment never closed | write it as an item of the list |

A choice names a point by the id the plan prints beside its line. `lot-bench.md:5:wi-lab-retry-lost` can be given whole;
the id alone is enough, and the note's name and the line only tell apart two points of one id. A point that proposes no id
is named by the slug of its words. So a note edited between the plan and `--write` gives a refusal, never another point.
`--take` is refused for a point that does not wait, and for an id that a node holds, here or on a branch, or that is a
letter away from one. What the choice went over is said beside the item.

A point waits when:

- **its id is taken** by a node (or an alias) that says something else; `--take` then asks for another id;
- **an item says nearly the same**, open or closed, or has an id a letter or an order apart;
- **a branch that is not merged holds it already**: a records branch whose pull request is open. origin is asked for
  its branches first, ten seconds at most;
- **two points of the notes** propose one id, or say nearly the same;
- **its own words say something is done**: « filed », « already fixed », a heading « Follow-ups filed »; or that there is
  nothing;
- **it has no mark of its own**: no id at its start and no priority; or a priority alone on a line that ends with a colon,
  which may only introduce its list;
- **it has an id, but no priority and no size, and no heading right above it says « to file »** (Follow-up, To file): most
  often a word on an item held elsewhere (« wi-x-y: in the next train »).

| Exit | |
|---|---|
| 0 | nothing is left: every point is written (in the plan: would be), about an open node or held by a prop that is set, handled, skipped, or for now |
| 1 | a point waits, is broken, unread, or left on a closed node; with `--write`, the others are written |
| 2 | a note, a choice or an option is refused: nothing is written |
| 3 | a write failed: it stops there, and stderr says what is written and what is not |

## What it cannot tell

No measure of words tells every twin. The bar was set on the items a real triage had folded into others: it stops one new
item in eight and one real twin in four. So **the three closest items are shown under every point**, with their status:
the real twin was among them two times out of three. Read them before `--write`. Two texts in two languages share no
word. Not compared at all: a branch no machine has pushed, another worktree's uncommitted files, a stash, an alias given on
a branch, the titles of another project's store (its ids are), and in a store that keeps its items in one file, any
unmerged branch (the plan says so).

The title is the lot's sentence, most often the defect rather than what is wanted, in the note's language:
`brain item set ID title=...` changes it, and gives the size and the module that were missing. The command does not write
the ids into the note; name there the id of a point that had none, or `brain leftovers check` still lists it.
