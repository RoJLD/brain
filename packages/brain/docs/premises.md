# Decision premises

A decision rests on things: an item still open, a setting, a measure under a threshold, a person's availability, a
rule. When one of them changes, the decision may need a second look. The ADR's prose says so (its Why, its « Revisit
if »), but prose is not something a query can follow. Decision premises make it graph data: typed edges from any node
that carries a choice, to what the choice assumes and to what would reopen it. `brain.premises` and
`research_graph.premises`, `wi-brain-decision-premises`; the format is the **decisions layer v2**.

```bash
brain decision premise add ADR --rests-on wi-x --kind item --holds open      # what the decision assumes
brain decision premise add ADR --revisit-when wi-x --when done --then "JSON"  # what would reopen it
brain decision premise add ADR --affects feat-y --effect weakens --via wi-x   # what an ADR does to a node
brain decision premise add NODE --assume "One person decides" --kind people   # a premise with no node of its own
brain decision premises NODE [--json]                                         # what bears on NODE, both ways
brain decision premise list [NODE] [--json]
brain decision premise rm NODE ID [--type rests_on|revisit_when|affects]
brain adr new TITLE ... --rests-on wi-x=open --revisit-when ms-y=done          # premises written with the ADR
```

## What carries premises

Any node that carries a choice with a reason: an ADR, a DDR, a spec, a rule, a hook, an item (its priority or its
placement), a milestone (its trigger), a feature (its status), a lesson. The facet is not an ADR field: every command
takes any node of the store as its source. The ADR's text is never edited; the premises live in the graph.

## The edges

| Edge | From | To | Props |
|---|---|---|---|
| `rests_on` | any node | any node | `kind`, `holds` (the value or state assumed), `since` (YYYY-MM-DD) |
| `revisit_when` | any node | any node | `kind`, `when` (required), `then` (the option to reconsider) |
| `affects` | an ADR | any node | `effect` (required), `via` |

The vocabularies, v1:

| Prop | Values |
|---|---|
| `kind` | `item`, `people`, `measure`, `outcome`, `dependency`, `technology`, `decision`, `config`, `calendar`, `doctrine` |
| `when` | `done`, `changed`, `above:N`, `below:N`, `after:DATE`, `wave-closed`, `published`, `judgement` |
| `effect` | `invalidates` (a premise no longer holds), `weakens` (holds less, or a measure drifts toward its threshold), `enables` (a better option's revisit condition is met), `confirms` (a premise newly measured true) |

## The Assumption node

A premise that has no node of its own (« one owner », « the weekly quota window ») is an **Assumption**, shared by
every choice that rests on it: `asm-<project>-<slug>`, made by `--assume` the first time and reused after (the same
statement; another statement needs another `--slug`). Its id is frozen at birth.

| | |
|---|---|
| status | `unknown` (the default), `holds`, `weakened`, `broken` |
| `statement`, `class` | required; class `checkable` (a script can tell), `watchable` (a watch flags it, a person judges), `judgement` (the default: a dated review) |
| `kind` | the edges' vocabulary |
| `check` | a versioned expression of when it holds: `v1:node ID in S,S`, `v1:config KEY == V` (`==`, `!=`, `<`, `<=`, `>`, `>=`), `v1:measure NAME < N`, `v1:date < YYYY-MM-DD`, `v1:visibility REPO == private` |
| `evaluated`, `review_by` | the day it was last evaluated, the day of a judgement's review |

A checkable Assumption must carry its check; the evaluator reads it (« The evaluator » below) and writes its status.
Another Assumption's status is written by hand.

## The commands write strictly, the readers tolerate

**Writing is strict.** An unknown `kind`, `when`, `effect` or `class`, a `revisit_when` without its `when`, an
`affects` without its `effect` or from a node that is not an ADR, a checkable Assumption without a check, a check
this engine cannot read, a premise written twice, a node that does not exist: refused, nothing written. `brain adr
new` checks its premises before it appends to the log, so a refused premise leaves the log as it was.

**Reading is tolerant.** A value a later engine added is kept in the file, shown as `other` and never evaluated. A
check of a later version (`v2:...`) reads the Assumption as `unknown`, never `broken`.

The edges go to the store's `edges/decisions.yaml` and the Assumptions to `nodes/assumptions.yaml`, written by these
commands; edit them by hand only to fix a typo.

## One edge per node pair, premises aside

The graph is a DiGraph: one edge per node pair. A premise often shares its pair with another edge (an item
`decided_by` an ADR it also `rests_on`; a choice that rests on an item and is revisited when it is done). So:

- the loader keeps **every** premise edge in its own table (`research_graph.premises.table`), and puts it in the
  DiGraph only when its pair is free: a premise never replaces another edge, whatever the files' order;
- `brain item link` refuses a second edge on a pair as before, but a premise neither takes the pair nor is refused by
  another edge on it; `brain item unlink` never removes a premise (`brain decision premise rm` does).

## The checks

`brain check` (through `research_graph check`):

| Check | Level |
|---|---|
| a premise whose end the store does not hold (a regenerated node gone): the store still loads, the premise is named | error |
| a checkable Assumption without a check | error |
| an `affects` from a node that is not an ADR (when the schema declares the layer's endpoints) | error |
| the same premise written twice | error |
| an unknown `kind`, `when`, `effect` or `class`; a v1 check this engine cannot read; a later version's check | advisory |
| the one-way-door ADRs in force (a Scope or a Target compatibility) that rest on no premise | a warning line; `brain adr target` names each one (`decision.premise-missing`) |

## The format, and a store made before

The decisions layer v2 adds the Assumption type, its statuses (`unknown`, `holds`, `weakened`, `broken`) and required
props (`statement`, `class`), and the three edge types with their endpoints. It is additive: a store at v1 loads and
checks as before, reads as one with no premise, and a write is refused with the way:

```bash
research_graph --store notes/graph layers upgrade decisions           # the plan: a diff of schema.yaml
research_graph --store notes/graph layers upgrade decisions --write   # then research_graph check
```

The upgrade appends what v2 adds to the store's own `schema.yaml` (its text and comments kept, the store's own types
in the `decisions` layer kept), moves the layer's version in `templates:` when the schema records one, and loads the
store with the result before it writes. A store a later engine moved past v2 is refused. `brain init` writes v2.

An engine at v1 (0.7.1 and before) reading a v2 store: the types are declared in the store's `schema.yaml`, so it
loads the premises as plain edges; on a pair another edge holds, the later one in file order wins in its DiGraph
(`edges/decisions.yaml` sorts before the other edge files but the generated ones, so its other edges win), with its
« collapsed edge » advisory. It runs none of the checks above.

The `--json` keys are a public contract (`v` 1, keys only added): `brain decision premises` prints `v, node, rests_on,
revisit_when, affects, rested_on_by, revisited_by, affected_by`; `brain decision premise list` prints `v, node,
premises, counts`. Each premise: `from, to, type, props, shown, end`, and `assumption` when its other end is one.

## The Setting node

A configuration value is a node a premise can name (`wi-brain-config-key-nodes`, the settings layer v1,
`brain.settingnodes`). `brain sync` writes one **Setting** per key of the brain's settings files that have a schema,
`config.json` (`brain config --keys`) and `permissions.yaml`, into `nodes/_generated_settings.yaml` and their
`decided_by` edges into `edges/_generated_settings.yaml` of the brain's own store whose schema declares the type
(`brain init` declares it; an older store: `research_graph layers add settings --write`, which needs the
decisions layer v2). It is a layer of its own, not a type of decisions, so a store at decisions v2 stays as it is.

```yaml
- {id: "cfg:brain:config:guards.refuse_token_read", type: Setting, status: active,
   title: "config.json guards.refuse_token_read",
   props: {key: guards.refuse_token_read, file: config.json, source: config.json, value: true}}
```

- **The id**: `cfg:<project>:<file>:<dotted.path>`, the project's registry id, the file's token (`config`,
  `permissions`; `projects`, `packs` and `mcp` kept for the registry files once they have a schema), the key's path.
  A part that is not `[A-Za-z0-9_-]+` (a map entry named `web.fetch`) is percent-encoded byte by byte
  (`never.web%2Efetch.why`), so an id reads back to one path. docs/formats.md, « Setting ids », is the contract.
- **The keys**: every key the schema names, set or not (`source: default` for one the file does not hold), and the
  entries of a map the file holds, with the keys under them it holds. A masked key (schemas/config.settings.json)
  shows `<masked>` and lists no entry, as `brain config list` shows it.
- **The props**: `key`, `file`, `source`, and `value` (a scalar, or a list of at most 20 scalars; a longer list gives
  `items`, its count; an object neither: its keys are nodes).
- **`decided_by`**: the ADRs of the change that last set the key's value, read from git. A change is a PR: each
  commit of the first-parent line from the merge base with the default branch (a merge is its whole PR), and the
  branch's own work from that merge base to the working tree, as one. Its ADRs are the headings it appends to the
  decision log; of those, the ones whose added text names the key (its dotted path; a one-part key in backticks),
  else all of them. A change that appends no ADR decides nothing. The same edges come out on a branch and after its
  merge, so the file a branch carries (`brain.views.CARRIED`) is the one the default branch regenerates.
- **A premise on a setting**: `brain decision premise add ADR --rests-on cfg:brain:config:views.strict --holds true`.
  A Setting may carry premises itself (« this budget rests on the 1M window »): it is a decision-bearing node.
- **A renamed key keeps its edges**: a config migration that renames a key declares it (`brain.migrations.rename`,
  or `step(..., renames={old: new})`); `brain.migrations.renamed` is the rename table. The Setting takes its new id,
  its old ids in `aliases`, and `brain sync` rewrites the store's hand edge files that name an old id. A removed key's
  node goes: a premise that named it is dangling, which `brain check` refuses by name.
- **A change of a setting**: `brain impact --diff` lists the Settings whose value it changes, with the ADRs behind
  them and the choices resting on them (docs/impact.md).

## The evaluator

`brain.premiseeval` (`wi-brain-premise-evaluator`; PREM-2, TG-2) reads the checks and the premise edges at zero token.
`brain sync` runs it once the Settings are written (so `brain refresh`, from a worktree); the alerts pass shows what a
sync would write; `brain decision premise eval` shows it by hand.

```bash
brain decision premise eval [NODE] [--json]        # a plan: what each check and trigger reads now
brain decision premise eval --write                # record the status changes, file the met triggers (as sync does)
brain decision premise eval --offline --today D    # no gh call; the checks read on day D
```

**The checks**, `v1`, each to `holds`, `broken` or `unknown` with its evidence:

| Check | Reads |
|---|---|
| `node ID in S,S` | the node's status; a node no store of the registry holds on this machine: unknown |
| `config KEY OP V` | config.json's KEY from its Setting node (`cfg:<project>:config:<key>`), else from config.json itself (a store without the settings layer); a masked key: unknown. V is JSON (`true`, `3`, `"x"`) or a bare word |
| `measure NAME OP N` | `probe:<name>` (the age in seconds of the dependency probe's last run on this machine), `ledger:cost.<N>d` (the API-price cost of the last N days, the token ledger), `ledger:sessions.<N>d` (its sessions), `node:<id>/<prop>` (a node's number: a limit's measured `value`); another source: unknown |
| `date OP YYYY-MM-DD` | today |
| `visibility OWNER/NAME == V` | `gh repo view` (one call per repository and pass, 15 s at most); offline, gh missing or refusing, garbage: unknown |

`==` and `!=` compare numbers as numbers and anything else as written (`true` is not `1`); `<`, `<=`, `>`, `>=` compare
numbers only (otherwise unknown). A check with no version, of a later version or malformed reads unknown, never
broken.

**A node of another store.** A premise, or a check, may name a node that another store of the registry
(`projects.yaml`) holds: `brain decision premise add` takes its id, and the evaluator reads it in that store, a
Setting against that project's config.json, a checkable Assumption by its own check there. When no store on this
machine holds the node, or two of them do, it reads unknown, never fine: the evidence says so and names the stores
that could not be read (a project that is not on this machine, a store that does not load). The stores are those of
the projects the Brain writes, whose ids `premise add` takes: one registered `access: read` is not looked into.
The evidence goes to the pass's own records, so nothing of a node of the personal sphere (`brain.scopes.personal`)
is copied there, unless the pass's project is in that sphere for certain (a scope tree that cannot be read, or a
parent it does not declare, is a doubt): the premise is judged all the same, and its evidence says only
`<id>: read in its own store`. A measure never takes such a node's number to record it (`brain tech measure`).

**What it writes**, and nothing else:

- **A checkable Assumption's status**, when its check says another one: `status`, `props.evaluated` (the day of the
  change), `props.evidence`, and a line appended to `props.history` (`YYYY-MM-DD was -> now: evidence`, the last 20
  kept). A check that reads unknown leaves the status as it is; an unchanged status writes nothing, so a daily sync
  leaves `nodes/assumptions.yaml` alone.
- **A met trigger, as a revisit question in the decision queue**: a DDR `ddr-<day>-revisit-<key>-<source>` (brain
  decision's own writer; options « Review it » (recommended), « Reconsider: THEN » when the edge names its `then`,
  « Keep it as it is »), never a change of the decision. Each trigger is filed once: `<key>` hashes the edge's type,
  ends, `when` and `holds`, and a DDR of that key in any state, archived included, in the checkout or on the default
  branch as git last fetched it (`origin/HEAD`, no network), keeps it from being filed again; a new edge is a new
  key. Two branches that file the same trigger before either merges still write two DDRs: archive the second
  (`brain decision ack ID --applied "duplicate of ID"`). The records' graph and the queue view are written again after
  a sync or `--write` files one.

**A trigger** is read on an edge whose source is still in force (not superseded, retired, dropped, archived, done or
reached):

| Edge | Met when |
|---|---|
| `revisit_when`, `when: done` | the target is done, reached, have, retired, answered, integrated, archived or dropped |
| `wave-closed` | the target is reached |
| `published` | the target is published, released or have |
| `after:DATE` | today is DATE or later |
| `above:N`, `below:N` | the target's number crossed N: an Assumption's `measure` check, read now, else a Setting's value or a node's `props.value` |
| `changed` | the target is a config.json Setting whose value differs from its value on the source's day (an ADR's date, else its `props.created`), along git's first-parent history; outside git, or another file: unknown |
| `judgement`, a `when` of a later engine | never evaluated, never filed |
| `rests_on` an Assumption | the Assumption is now `broken` |
| `rests_on` a Setting, with `holds` | the Setting's value is not `holds`; a masked one: unknown |

**What it lists**, for a person: the judgement Assumptions by `review_by` (due once the day is reached), and the
watchable ones with the technology watch's matches (`brain.watch`) on them or on the technologies they limit
(`limited_by`), since their `evaluated` day (else 30 days): evidence, never a status.

**Its readers**: the alerts pass (source `premise`, level info unless the project's `levels: {premise: ...}`: a
decision goes to the queue, never a wake-up, TG-3; a key to declare only once every machine runs this engine: an
older one refuses an unknown source) names a status to record or a trigger to file that no sync has written yet,
read offline and never with `--quick`; `brain digest`'s « Premises » section lists the status changes of its window and the reviews due by its
end.

The `--json` keys are a public contract (`v` 1, keys only added): `v, today, store, assumptions, triggers, judgement,
watchable, counts`; each assumption `id, check, was, state, status, evidence, changed`; each trigger `key, from, to,
type, when, holds, then, state, evidence, filed`; each judgement `id, statement, review_by, due`; each watchable `id,
statement, since, matches`.

**Extension points**: a `weakened` status (a measure drifting toward its threshold) and the « expected revisit »
from the forecast are not read yet. A limit's `props.value` is written by `brain tech measure` (wi-brain-tech-triggers),
read by `measure node:ID/value` and by `above:N` on a limit without a measure check (a checkable limit's
`above:N` reads its measure now, never that snapshot); an alternative's `trigger` written as a v1 check is a trigger of this
evaluator, type `alternative_to`, met when its check holds ([tech.md](tech.md#measured-limits-and-triggers)).

## The impact of a change

What a change does to the decisions in force, at zero token (`brain.decisionimpact`, `wi-brain-decision-impact`):

```bash
brain decision impact NODE [--as V] [--depth N] [--json]   # a node, an ADR, a setting (cfg:... or its key) or a DDR
brain decision impact --diff [BASE|A..B] [--json]          # from a change: the entry adapters, as brain impact --diff
brain decision ask ... --touches 1=ID[,ID] --touches 2=ID  # what each option would touch, walked before the answer
brain adr new ... [--affects ID=EFFECT[:VIA]] [--no-affects]
```

- **The entries.** A node named: « if it changes »; `--as V`: « if its value or status becomes V » (JSON when it reads
  as JSON: `true`, `3`). A setting is named by its id or its key (`guards.x`, `permissions:allow`, `config:guards.x`).
  A DDR: each option's `touches`, one walk per option. `--diff`: the entry adapters by file kind of `brain impact
  --diff` (code to CodeRefs, the settings files to Settings, docs to Doc sections, the decision log to the ADRs it
  gains, `records/ddr` to DDRs, the store's node files to the nodes they add, change or remove with their status,
  locks to the Package nodes anchored in them).
- **The traversal.** From each changed node, the edges that make a choice depend on it: the `rests_on` and
  `revisit_when` into it (the premise table, every one even when it shares its pair), the `decided_by` and
  `implemented_by` into it, an `affects` into it; out of a changed ADR its recorded `affects` (their own effect) and
  the ADR it `supersedes`; out of a changed Setting the ADRs that decided it. A choice invalidated, weakened or enabled
  is itself at stake: the walk goes on from it, `--depth` levels in all (default 2), what rests on it weakened, what
  it decided or what is revisited with it to review. The other stores of the registry whose edges name a node reached
  are walked the same way.
- **The effects**, one per node reached (the strongest, then the nearest):

| Effect | When |
|---|---|
| `invalidates` | it rests on a node removed, retired, dropped or superseded, or its `holds` differs from the new value or status; the ADR a new one supersedes |
| `weakens` | it rests on what changes with no `holds` to compare (or no new value known), or on a choice itself at stake; it was decided by a node now gone |
| `enables` | its revisit trigger is met: `changed`; `done`, `wave-closed`, `published` on a node now done, reached, published...; `above:N`, `below:N` past N; `after:DATE` past. Its `then` is the better option it may now take |
| `confirms` | its `holds` equals the new value or status |
| `review` | related, the effect not computable: decided by or built from a changed node, a trigger not met or of judgement, an `affects` of an effect this engine does not know (kept in `recorded`) |

- **Criticality.** A WorkItem reached carries its criticality index from the project's last saved forecast (`brain
  forecast`: the share of futures in which it lies on a group's critical chain, its highest), `None` without one.
- **`brain adr new` records `affects`.** `--affects ID=EFFECT[:VIA]` writes them, checked before the log is written.
  With `--reverses` or `--decides`, the walk one level from the ADR it supersedes (as removed) and the nodes it decides
  (as changed) is read before any of its edges is written; each node it finds with an effect is an `affects` edge
  from the new ADR (`via` the node it went through), the others are printed to review; `--no-affects`: neither.
- **`brain decision ask --touches N=ID[,ID]`** (N an option's number, 1-based, or its label) writes the option's
  `touches` in the DDR (an added key of the DDR's options, docs/formats.md) and prints what each option would put at
  stake; an id the store and the registry do not hold is refused before the DDR is written.

The `--json` keys are a public contract (`v` 1, keys only added): `v, entry, changed, at_stake, counts, notes`, and
`options` for a DDR (each `label, touches, changed, at_stake, counts`). A row of `at_stake`: `id, type, status,
title, effect, edge, via, why, depth, store, critical`, and `holds`, `when`, `then`, `recorded` when its edge says
them; `changed`: `id, how` (asked, added, changed, removed), `before, after, source`.

## The backfill

Before the decisions layer v2, a decision's premises were prose. `brain decision premise list --propose` reads that
prose at zero token and proposes the premise edges it names by id; it writes nothing (`brain.premisepropose`,
`wi-brain-premises-backfill`):

```bash
brain decision premise list --propose [NODE] [--live] [--json]
```

- **From the « Revisit if » of each ADR in force** (the reader of `brain adr revisit`; a superseded ADR and a field
  left TODO are skipped): one `revisit_when` per node it names by id, per wave it names (`wave s9`, `(s9)`, the
  release it shipped as) and per dotted config key that has a Setting node. The `when` follows the target:
  `wave-closed` for a wave, `changed` for a Setting, `done` for a WorkItem, Milestone, DDR or Feature, else
  `judgement` (a spec, an ADR, a rule, a lesson: none of their statuses says done).
- **From the reason props of each node**: `priority_reason`, every `decided_*` and a milestone's `trigger` give one
  `rests_on` per node they name: the choice the prop explains rests on it.
- The `kind` follows the target: `item` (WorkItem, Milestone, Spec, Feature, a wave), `decision` (ADR, DDR),
  `doctrine` (Rule, Lesson), `config` (Setting).
- **The state** says what recording it would do now: `open` (not met: the evaluator files it when its target
  closes), `met` (met already, after the ADR's day: `brain adr revisit` already lists it), `known` (the target
  closed on or before the ADR's own day: the ADR was written knowing it), `judgement` (never evaluated), `-` for a
  `rests_on` to a node (the evaluator reads only an Assumption's or a Setting's).
- **`met` and `known` file at once.** The evaluator compares no day: either one, once recorded, is filed as a revisit
  DDR by the next `brain sync`. Such a proposal says `files_at_once: true` (the text view: « files a revisit DDR at
  once ») and carries no add line (`command` empty): record it by hand only to put that question in the queue.
- **Live**: an ADR that still decides a node not closed (a `decided_by` from a node not done, reached, have, retired,
  answered, integrated, archived, dropped or superseded), or a node not closed. `--live` keeps only those (with
  `--propose` only: refused without it).
- **Left out and counted**, each once and over every source (`--live` or not): a premise already recorded
  (`recorded`), a reason prop's target the node is already `decided_by` (`decided`), an ADR of the log the store has
  no node for yet (`no_node`: `brain sync` writes it). Left out: a node naming itself, an id the store does not hold.

A proposal is not a premise. The parser cannot tell a trigger from a consequence (« then wi-x »), a citation or an
item's history (« filed by wi-x »), nor a `done` from « wi-x shows no gain » (a judgement): a session reads each
proposal's `said` (the clause that names it) against its ADR or prop, keeps the ones that hold (changing the `when`
where the text asks for another) and records them with the proposal's `command`. The ADR's text is never edited.

The `--json` keys are a public contract (`v` 1, keys only added): `v, node, proposals, counts`; each proposal `from,
to, type, props, source` (`revisit`, `priority_reason`, `decided_*`, `trigger`), `said` (the clause
that names it, a window centred on the id past 240 characters), `state, files_at_once, live, day, end` (`id, type,
status, title`), `linked` (the other edge types already between the two nodes) and `command` (empty when
`files_at_once`); `counts`:
`proposals, revisit_when, rests_on, live, open, met, known, judgement, recorded, decided, no_node, by_source`.
