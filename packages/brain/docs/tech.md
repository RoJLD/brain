# The technology layer: choices, alternatives, limits and the rings

The bricks of a project rest on technical choices: a format, a library, a service, a model, a class of hardware. The
technology layer makes each choice a node of the project's graph, tied to the ADR that made it, to what uses it, to
what it needs, to its ceilings and to the alternatives that would replace it, with the condition that would reopen
each one. Everything here runs at zero token: the commands read the graph store.

The module is `brain.techgraph`, the command `brain tech` (`brain.commands.tech`), the layer `tech` of
research_graph's catalogue (`src/research_graph/templates/layers/tech.yaml`).

## Adding the layer to a store

The layer is not in `brain init`'s base schema. A store takes it by research_graph's plan, then its write:

```bash
research_graph --store notes/graph layers add tech            # the plan: a diff of schema.yaml
research_graph --store notes/graph layers add tech --write
```

It requires the decisions layer at version 2 (the Assumption type): a store made before it upgrades that layer first
(`research_graph --store notes/graph layers upgrade decisions --write`); `brain tech` names both steps when a store
lacks them. Nothing else changes for a store without the layer: `brain sync` writes no rings view, `brain check` asks none.
`research_graph layers propose` offers it to any typology at the launch and deliver stages. A store whose edges name
another store's ids passes those stores to the plan as `check` does (`--foreign-store LABEL=PATH`).

## The nodes and edges

| Type | Id | What | Props |
|---|---|---|---|
| `Technology` | `tech-<slug>`, frozen; other names are aliases | a technical choice | `ring` (adopt, trial, assess, hold, superseded) and `kind` required; `licence`, `vendor`, `local`, `switching_cost` (low, medium, high), `url`, `since`, `modules`, `expertise` |
| `ResearchQuestion` | `rq-<slug>` | an open problem a choice waits on | `problem` required; `impact_if_solved`, `horizon` (engineering, lab-spike, research) |
| `WatchSignal` | `watch-<slug>` | what to watch for a technology or a question | `source` required (github-releases, arxiv, rss, hn, huggingface, manual); `repo`, `query` or `feed`, `action` |
| `Assumption` (decisions layer) | `asm-<project>-<slug>` | a ceiling of a technology, reached by `limited_by` | `statement`, `class` (watchable, or checkable with a `v1:` check), `kind: measure`, `metric`, `threshold`, `failure_mode`, `measured_by` |

A limit is an Assumption rather than a type of its own: the premises' evaluator (`docs/premises.md`) reads it like any
other premise, and the operations layer keeps its `Limit` for a stage's budget or quota.

| Edge | From -> to | Props |
|---|---|---|
| `alternative_to` | an alternative Technology -> the Technology in force | `why_not_now`, `trigger` (what would reopen it) |
| `limited_by` | Technology -> Assumption | |
| `benchmarked_by` | Technology -> the item or experiment that benches it | |
| `watched_by` | Technology or ResearchQuestion -> WatchSignal | |
| `decided_by` | Technology -> ADR | |
| `used_by` | Technology -> a feature, a project, a code ref (its modules are `props.modules`) | |
| `depends_on` | Technology -> a Technology it needs (a real constraint: replacing it reopens this one) | |
| `blocked_by` | an alternative -> the research question or the item that blocks it | |
| `implemented_by` | Technology -> the Package nodes of the dependency watch | |
| `cites` | ResearchQuestion -> a source of the reference library | |

The names this layer brings (`alternative_to`, `limited_by`, `benchmarked_by`, `watched_by`) have their endpoints
checked by `research_graph check`; the names other layers share (`used_by`, `implemented_by`, `blocked_by`, `cites`,
`depends_on`) keep the endpoints of the layers that own them. The nodes live in `nodes/tech.yaml`, the edges in
`edges/tech.yaml` (an Assumption in `nodes/assumptions.yaml`, beside the other premises).

## Writing

```bash
brain tech add tech-yaml-git --title "YAML in git as the graph's truth" --ring adopt --kind format \
  --licence MIT --local --switching-cost high --module A1 --alias yaml --adr adr-2026-01-02-keep-the-graph-in-yaml
brain tech add tech-graph-db --title "An embedded graph database" --ring assess --kind library \
  --alternative-to tech-yaml-git --why-not-now "no query needs more than two hops" --trigger "a walk over 250 ms"
brain tech limit tech-yaml-git --statement "A walk of the whole store stays under 250 ms" --metric "ms per walk" \
  --threshold 250 --measured-by "ledger:walk_ms"
brain item add rq-multi-hop --type ResearchQuestion --status open --title "Do multi-hop queries pay?" \
  --prop problem="a query over three hops" --file nodes/tech.yaml --edges-file edges/tech.yaml
brain item link tech-graph-db blocked_by rq-multi-hop --edges-file edges/tech.yaml
brain item set tech-graph-db props.ring=trial          # a ring moves; the rings view follows at the next sync
```

`brain tech add` checks every target (the ADRs, what uses it, what it needs, the choice it is an alternative to)
before it writes anything: a refusal leaves the store as it was. An ADR just appended to the log is a node after the
next `brain sync`. `brain tech limit` makes the Assumption watchable, or checkable when `--check v1:...` gives its
check (`v1:measure ledger:x < 3`, the premises' v1 grammar).

## Reading

- `brain tech why TECH [--json]`: its ring, kind, licence, vendor, locality, switching cost, modules, the ADRs behind
  it, its limits, what uses it, what it needs, what implements and watches it, its alternatives.
- `brain tech alternatives TECH [--json]`: each alternative, why not now, what would reopen it, its switching cost,
  its bench and what blocks it; and what TECH is itself an alternative to.
- `brain tech deps TECH [--json]`: what it needs, declared (`depends_on` between technologies, walked to the end, a
  cycle stopped where it closes), then the packages that implement it once the dependency watch writes them.
- `brain tech dependents TECH [--json]`: what needs it (the technologies, walked back), what uses it or them, and
  their modules: what breaks or must be reviewed if it goes.
- `brain tech rings [--module M] [--expertise E] [--json]` (bare `brain tech` too): the active technologies by ring,
  then `other` for a ring this engine does not know (kept as written, never rewritten).

A technology answers to its id or any alias, case and separators folded (`brain item alias add` gives it more).

## The rings view

`brain sync` writes `tech_rings.md` beside the store's board (`notes/tech_rings.md` for a project's first store) once
the store has the layer; `brain tech rings --write` writes it alone. It is a generated view (`GENERATED by` in its
head): `brain check` names it when stale, and on a branch it follows the one writer of the views
([views.md](views.md)). A section per ring, a row per technology: its kind, modules, licence, locality, the ADRs that
decided it, its alternatives and what it is an alternative to; each cell escaped for a Markdown table (`|`, line
breaks, `&`, `<`, `>`).

## What comes later

- Machine-checkable triggers and measured limits (`brain tech measure`, `brain tech triggers`, a crossed trigger as a
  question in the decision queue, never a switch): wi-brain-tech-triggers.
- The watch driven by the graph: `brain watch` fetches the WatchSignal nodes (GitHub releases, RSS or Atom) and
  matches them ([watch.md](watch.md)); its other sources and the digest's section: wi-brain-tech-watch's next slices.
- The Package and Platform nodes under each choice (`implemented_by`), from the locks: wi-brain-dependency-watch.
- A Technology `implements` a Mechanism of the concept layer, once that layer exists.
