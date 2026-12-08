# The concept layer: ideas, the mechanisms that realise them, and their analogies

A project's graph says what it builds (its organs, its code), how it runs and what it chose. The concept layer adds the
level of ideas: a **Concept** is a domain-neutral idea (recurrence, gating, continuous-time state, credit assignment);
a **Mechanism** is a concrete realisation of one or more concepts (an LSTM's forget gate, a neural ODE, a membrane, a
learning rule), artificial, biological, mathematical or physical. Mechanisms are compared, by `analogous_to` edges
that say how strong the analogy is, which variable maps onto which, and where it stops holding.

Two types, not one: a Concept is what an analogy is *about*, a Mechanism what is *compared*; « a mechanism analogous
to a concept » is a category error, and the layer's endpoints refuse it. A Technology (the tech layer, [tech.md](tech.md))
or a CodeRef **implements** a Mechanism: a choice is tied to the idea it realises, and never becomes one.

The layer is `concept` in research_graph's catalogue (`src/research_graph/templates/layers/concept.yaml`, version 1).
This release ships its schema and its checks; the commands that read it (`brain concept show|analogies`), the
generator of proposed nodes and the state of the art per concept are later items.

## Adding the layer to a store

The layer is not in `brain init`'s base schema and requires no other layer. A store takes it by research_graph's plan,
then its write:

```bash
research_graph --store notes/graph layers add concept            # the plan: a diff of schema.yaml
research_graph --store notes/graph layers add concept --write
```

`research_graph layers propose` offers it to the research and ai-ml typologies at the explore and build stages.
Nothing changes for a store without the layer.

## The nodes and edges

| Type | Id | What | Props |
|---|---|---|---|
| `Concept` | `concept-<slug>`, frozen; other names are aliases | a domain-neutral idea | `definition` required; `domain` (computation, dynamics, learning, biology, control...), `formal` (an equation) |
| `Mechanism` | `mech-<slug>`, frozen; other names are aliases | a realisation of one or more concepts | `kind` required (artificial, biological, mathematical, physical); `equation`, `source`, `scale` |

Both take the statuses `proposed` (written by a generator, waiting for its review), `active` and `retired`.

| Edge | From -> to | Props |
|---|---|---|
| `realizes` | Mechanism -> Concept | `degree`: `full` or `partial` |
| `analogous_to` | Mechanism -> Mechanism | `strength` required: `formal` (a derivation maps one onto the other), `functional` (same role, other equations) or `metaphor` (named after, nothing maps); `mapping` (which variable is which) required when formal; `breaks_at` (where it stops holding) |
| `special_case_of` | Mechanism -> Mechanism | `condition` |
| `derived_from` | Mechanism -> Mechanism | `year`, `paper`: the genealogy |
| `requires`, `enables` | Concept -> Concept | |
| `implements` | Technology or CodeRef -> Mechanism | the bridge to the tech and code layers |
| `instance_of` | Process -> Concept | the bridge to a domain's process type |
| `defined_in` | Concept or Mechanism -> any node | where it is defined (a paper, a source) |
| `uses` | a module -> Mechanism | not checked: the name is shared with the research layer |
| `tests` | an experiment or a record -> Concept or Mechanism | not checked: the name is the research layer's |

## Writing

The nodes and edges are written by the generic commands:

```bash
brain item add concept-gating --type Concept --status active --title "Gating" --prop "definition=a learned signal scales what passes" --file nodes/concepts.yaml
brain item add mech-lstm-gate --type Mechanism --status active --title "An LSTM's forget gate" --prop kind=artificial --file nodes/concepts.yaml
brain item link mech-lstm-gate realizes concept-gating --prop degree=full --edges-file edges/concepts.yaml
brain item link mech-rnn-step analogous_to mech-euler-ode --prop strength=formal --prop "mapping=hidden state = h(t)" --prop "breaks_at=a gated step" --edges-file edges/concepts.yaml
```

## The checks

The rules on an edge's props are the store's schema (`edge_props:`, [formats.md](formats.md)), so the check and the
writers apply the same ones:

- `research_graph check` (and `brain check`) refuses an `analogous_to` without `strength`, with a strength outside
  `formal`, `functional` and `metaphor`, or `formal` without `mapping`, and a `realizes` whose `degree` is neither
  `full` nor `partial`;
- `brain item link` and every writer of the `brain` command refuse to write such an edge, and write nothing (`brain item
  add` checks its edges before it writes its node);
- a Concept without `definition` or a Mechanism without `kind` does not load (the layer's required props);
- an edge outside its endpoints (a Mechanism `analogous_to` a Concept) is refused by `check`.

An older engine reads the nodes as any typed node its schema declares and checks no edge prop. A rule key this engine
does not know (a later layer version's) is read and left out of the check. `brain schema diff` reads a new rule on an
edge type the store had as a narrowing.
