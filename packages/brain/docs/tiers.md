# The tier registry and its genres

The tier registry (`brain.tiers`, the engine's `src/brain/tiers.yaml`) says, for everything the engine can plug in,
what it costs to have, which profile brings it in (Lite, Défaut, Recommandé, Personnalisable), what it needs and what
replaces it when it is missing. `brain check --all` refuses an entry that does not say so. The registry holds three
genres of entries, each with the same tier keys and its own:

| Genre | Where | What it is | Its own keys | Checked by | Reported by |
|---|---|---|---|---|---|
| capability | `tiers.yaml` `capabilities:` | a part of the engine (the rules, the backlog, the cockpit, the vault...) | `auto`, `install`, `depends_on`, `uses` | `brain.tiers.check` | `brain doctor`, `brain profile`, `brain mod` |
| stack | `projects.yaml`, a repo's `stacks:` | a service a project starts (a Compose stack, GitNexus) | the stack's own (`start`, `health`...) | `brain.tiers.check`, `brain.stacks` | `brain health STACK` |
| graph adapter | `tiers.yaml` `adapters:` (the engine's); `config.json` `knowledge.adapters` (the owner's) | a translation between research_graph's model and another graph (a format, a database, a notes service) | see below | `brain.graphadapters.check` | `brain health ADAPTER` |

The tier keys (described at the top of `tiers.yaml`): `title`, `class` (core, extra, service), `profile` (lite,
default, recommended, custom), `provides`, `requires` (facts of `brain doctor` or `env:NAME`), `resources`,
`fallback`, `recommend_when` (profile recommended only), `status` (built or planned, with its `item`), `install`
(`{pip: EXTRA}`).

## Graph adapters

research_graph's model is the pivot: a node has an id, a type, a status, a title, props and an anchor; an edge a
source, a type and a target. Every adapter translates to that model or from it, never from one tool to another: nine
tools need nine translations, not seventy-two. A graph database is never a source: an export to one is disposable,
rebuilt from the store; GitNexus stays a query, never copied into a store.

Each adapter is declared once (`brain.graphadapters`, the shape `graph-adapter` v 1 in
[formats.md](formats.md#the-formats)):

```yaml
adapters:
  jsonld:
    genre: graph                 # the only genre this engine knows
    title: a graph store as one JSON-LD 1.1 document, read by any RDF tool (the first graph adapter)
    direction: export            # query | export | import | sync
    exit: machine                # machine, or an exit of brain.classes (git-public, third-party, offsite...)
    source: graph                # the store it projects or fills (graph: the research_graph store given)
    key: id                      # the stable key the target keeps; the target's own id never comes back
    owns: []                     # the fields the target is the authority for
    select: {}                   # what leaves, opt-in ({}: what the command selects)
    class_ceiling: private       # the highest class it moves
    format: {id: brain-graph-jsonld, v: 1}
    command: brain graph export --format jsonld
    state: none                  # none, or adapters/<id> under $BRAIN_HOME
    class: core
    profile: lite
    provides: [graph export, JSON-LD]
    requires: []
    resources: {}
    fallback: the store's own YAML files, read by research_graph or any YAML tool
```

- `direction`: `query` reads the target live and copies nothing (GitNexus); `export` writes a store to the target;
  `import` writes the target into a store's inbox; `sync` both ways.
- `exit`: where the data goes, or comes from. `machine` is a file, a folder or a database on this machine; any other is
  an exit of the data classes (`brain classes`, [vault.md](vault.md)): `git-public`, `git-private`, `offsite`,
  `backup`, `devices`, `third-party` (a notes or documents service), `cloud-model`, `local-model`.
- `owns`: the fields the target is the authority for; `narrow_return` (an export's): what comes back from the target's
  view (the ideas, the links), nothing else.
- `state`: a target's id table lives under `$BRAIN_HOME/adapters/<id>/`, rebuilt when it is lost, never a second
  source and never anywhere else.
- `format` and `command` (optional): the format it writes or reads, and the command that runs it. Nothing in the
  registry runs an adapter.

An import runs through `brain graph import ADAPTER` ([graph-import.md](graph-import.md)): its `format` names the
reader (`md-records` v 1, Markdown records with a YAML front matter), its `select` what it reads, and its store is a
generated one of its own (`$BRAIN_HOME/adapters/<id>/graph` with `state: adapters/<id>`), replaced whole at each run,
so it owns nothing.

The owner declares an adapter of their own in `config.json` `knowledge.adapters`, a mapping `{id: declaration}` with
the same keys (the list of names it held before, `[obsidian, notion]`, stays valid: names, no declaration). An owner's
id never takes an engine adapter's, a capability's, a stack's or a `brain health` check's name.

An export runs through `brain graph export --to ADAPTER` ([graph-export.md](graph-export.md#through-an-adapter)):
its `format` picks the writer (`brain-graph-jsonld` v 1, or `brain-graph-lens` v 1, the lens document a graph
gateway serves), its `class_ceiling` caps `--ceiling`, and with `state: adapters/<id>` the file goes to
`$BRAIN_HOME/adapters/<id>/`. The engine declares both formats as adapters of its own, `jsonld` and `lens`.

### What brain check refuses

`brain check` (its registry pass, `brain check --all` too) refuses:

1. **a declaration without a fallback or a class ceiling**: every adapter says what replaces it when it is missing, a
   core one too, and the highest class it moves;
2. **a non-empty `owns` without `direction: sync` or a declared `narrow_return`**: a target owns a field only where
   something comes back from it; a `query` owns nothing, and a narrow return is an export's;
3. **a ceiling above what the exit admits**: the highest class the data classes' policy lets reach the exit in clear
   or on opt-in (`brain.classes.POLICY`; sealed does not count, an adapter writes its target in clear). `machine`
   admits all but `secret`; `third-party` admits `private` on opt-in only, so its declaration names what is marked to
   leave in `select`; `git-public` admits `public`.

It also refuses a built two-way sync (`direction: sync` is declared `planned`, with its item, until a view and a narrow
return have worked), a key it does not know (a declaration never narrows silently: an older engine refuses a newer
key rather than ignore it), and the type errors of each key.

### brain health ADAPTER

`brain health jsonld` (`brain health adapters`: every declaration) reports a declaration against this machine: its
direction, exit, ceiling and profile, each requirement met, missing or unknown (`env:NAME` from the environment, a fact
from the probe of `brain doctor`), its fallback when one is missing, its state folder and its command. Exit 1 when a
named adapter lacks a requirement (its fallback holds) or its declaration is refused; under `--all`, an adapter that
can run is silent and nothing fails.

```text
$ brain health jsonld
jsonld OK (export, exit machine, ceiling private, profile lite)
  requires nothing
  command  brain graph export --format jsonld
```

### Not yet

- The profile does not switch an adapter on or off: each runs when its command is called (`brain profile` lists the
  capabilities and the stacks). A service target (a database) is switched once one is built.
- A layer's projection (the GitNexus template id, the node colours: GT-6) is the layer's own key, read by the export to
  GitNexus; it is not an adapter's.
- The targets (Neo4j CSV, LadybugDB, the A1 gateway, a Logseq import, a research project's own graph) are each their
  own slice, each declared here when built.
