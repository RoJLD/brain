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

Nothing evaluates a check yet (`wi-brain-premise-evaluator`, after 1.0): the status is written by hand. A checkable
Assumption must carry its check.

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

## What comes next

Settings (`cfg:<project>:<file>:<key>`, generated from `config.json`) so that a premise can name a configuration
value (`wi-brain-config-key-nodes`); the evaluator of the checks (`wi-brain-premise-evaluator`); the impact walk that
lists the decisions a change reopens, by effect (`wi-brain-decision-impact`); the premises of the past ADRs, proposed
from their « Revisit if » (`wi-brain-premises-backfill`, `brain adr revisit` is its parser).
