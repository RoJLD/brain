# The registry of the graphs

A project's knowledge sits in several graphs: the layers of its graph stores (work, decisions, records, features,
code, docs and tests, lessons, and layers of its own), the overlays it reads from other repos, the code index of its
repos, the documentation graphs it reads from other projects, and the files some layers are generated from. Each had
its own command (`research_graph layers`, `brain projects`, `brain index`, `brain docgraph join`) and none listed them
all. `brain graphs` puts them in one list, per project or for every project, at zero token. It writes nothing: no
store, no record, no cache. `brain.graphs`, `wi-brain-graph-registry`. `brain graphs search` searches inside them,
through one local index (« Searching the graphs »).

```bash
brain graphs                      # the project at the current folder
brain --project lab graphs --json
brain graphs --all                # every registered project, then the projects the brain only reads
```

It exits 0: it is a report. A store that does not parse, a missing file or a code index declaration this machine
cannot serve is shown on its row and never stops the list. `--project` and `--all` together are refused.

**The personal sphere.** `--all` (the list, the atlas and the search) leaves out each project of the personal sphere, by
the rule of `brain serve` ([serve.md](serve.md), one function: `brain.scopes.personal`): under the scope tree's sphere
`personal`, or with a class floor of confidential or stricter. Its store is left out too where another project shares or
overlays it. The list names these projects on stderr; the search names their stores in `skipped`, with no class and no
count. `--all --personal` reads them, in the owner's own terminal: the flag is refused in an agent's session (exit 2).
One project, named with `--project` or stood in, is listed and searched as any other, and the cockpit (`brain tui --all`),
the owner's own screen, keeps them all. A project whose place in the scope tree is unknown (`scopes.yaml` missing or
unreadable, a parent nothing declares) counts as personal until it is known.

## What it lists

| Section | Kind | What it says | Read from |
|---|---|---|---|
| store | `intention` | each layer of each graph store of the project, then each overlay (`read_only`) | the store's `schema.yaml`, `nodes/`, `edges.yaml`, `edges/`, the layer catalogue, git |
| code index | `federated` | each repo of `code_index:`, once per backend this machine has or that recorded it, and its state against the branch head (`OK`, `STALE`, `NOT INDEXED`, `ERROR`) | the backends' records under `$BRAIN_HOME`, git; no service is called |
| docgraph | `federated` | each documentation graph under the root's `docgraph/`, its node and edge counts and the commit it describes; a read project's pinned copy goes under that project with `--all` | `docgraph/*.json` (`brain docgraph pin`) |
| source | | the files beside the graph: decision logs, journals, ledgers, stacks, schedules, then, for the project that owns its root, `records/`, `memory/`, the neutral source (rules, procedures, MCP servers) and `config.json` | the registry entry, the root |

### A store's layers

- **Which layer.** A node type is in the layer the store's own `schema.yaml` `layers:` names, else in the catalogue's
  layer that holds it (`research_graph layers`), else in no layer (`name` null, shown `(no layer)`). An edge counts,
  among the catalogue's layers that declare its type, in its source node's layer, else its target node's, else the
  first one the store holds; a type no held layer declares counts in its source node's layer. A node or edge file
  that does not parse is left out and named in the store's `error`.
- **Version.** `version` is what the schema's `templates:` recorded (`null` when it did not), `catalogue_version` the
  engine's catalogue's, so a store behind the catalogue shows both.
- **Written or generated.** `generated` when every file that holds its nodes and edges is a `_generated_*` file
  (`brain sync` rewrites them), `written` when none is (commands write them: `brain item`, `brain lesson`...), `mixed`
  otherwise; `generator` is the catalogue's generator for the layer, else `brain sync` (empty for a written layer).
- **Freshness.** The last commit of the layer's files (`commit`, `day`) and whether one of them has uncommitted
  changes (`uncommitted`); `null` when the store is not in a git checkout.
- **Entries.** `query`: the catalogue's commands for the layer; `impact`: `research_graph impact <id>`, and `brain
  impact --diff` for the code layer; `read_by`: the engine's commands and cockpit panels that read it now.
- **Speciality.** `speciality` is what the catalogue's layer file says the layer serves (GA-3): development,
  decisions, operations, research or knowledge, a word outside them as written (a newer catalogue's: shown, never
  refused), `null` for a layer of the store's own or no layer. The text groups a store's layers under one heading
  per speciality, in that order, then the words outside it (sorted), then `(no speciality)`; the planned layers'
  line groups them the same way (`development: code, delivery; operations: fleet`).
  `research_graph layers --by-speciality` lists the whole catalogue so.
- **Planned.** The catalogue's layers the store does not hold (no node, no `templates:` entry, no `layers:` key),
  each with the command that adds it (`research_graph --store <the store's full path> layers add NAME`, a plan
  first). An overlay, another repo's store, gets none.
- **git.** Every call is read only (`git --no-optional-locks`: `git status` never refreshes the index under a
  concurrent commit); a checkout's status is read once per run and the calls run side by side.

## The `--json` keys (v 1)

A public contract: keys are only added, never renamed or removed; a change of a key's meaning is `v` 2. A reader keeps
a key it does not know, and shows a layer, kind, mode, speciality, backend or state it does not know as it is. A
layer's and a planned layer's `speciality` were added in 0.12.0 (wi-brain-graph-specialities); an older engine's
document has none: read it as `null`.

```text
{v, scope: project|all, projects: [
  {name, title, root, access: write|read, found,
   stores: [{path, kind: intention, read_only, error, nodes, edges,
             layers: [{name, catalogue, version, catalogue_version, title, speciality | null,
                       mode: written|generated|mixed, generator, files, types: {type: n}, nodes, edges: {type: n},
                       edge_count, freshness: {commit, day, uncommitted} | null, query, impact, read_by}],
             planned: [{name, catalogue_version, title, speciality | null, add}]}],
   code_index: [{repo, backend, kind: federated, state, why, query, impact, read_by}],
   docgraph: [{name, path, kind: federated, read_only, ok, error, ref, nodes, edges, read_by}],
   sources: [{name, kind: files|inline, paths, exists, files, freshness, read_by}]}]}
```

Paths are relative to the project's root (a store outside it keeps its full path). A project the brain only reads
(`access: read`, with `--all`) has no store, code index or source: only its pinned documentation graph, when one is
kept.

## The atlas

`brain graphs --atlas` says what each graph of the list **is**: the federation's atlas (every graph stays in its
store with its writer; nothing is copied or merged). `brain.atlas`, `wi-brain-graph-atlas-registry`.

```bash
brain graphs --atlas                    # the project at the current folder
brain graphs --atlas --all --json       # every project but the personal sphere's, then those the brain only reads; the hub's map reads this
```

It reads what `brain graphs` reads, plus each store's edges once (the Brain's own store of about 30,000 edges in a few
seconds), and writes nothing. Like the list, it exits 0 and shows a problem on its row.

### One entry per graph

| Kind | Typology | Role | Backend | Freshness |
|---|---|---|---|---|
| `store` | `property-multigraph` | `source` (a store whose layers are all generated: `generated`) | `yaml` | the last commit of its files (`current`, its reason « source of truth, last written DAY (COMMIT) », uncommitted changes said); `unknown` outside git; `missing` when it is no store or its project's root is not on this machine; `unreadable` when its `schema.yaml` or a node or edge file does not parse (the file and the error its reason: what was counted is not the whole store) |
| `overlay` | `property-multigraph` | `import` (another repo's store, read only) | `yaml` | as a store's, « read from another repo » |
| `code-index` | `code-property-graph` | `analysis` | `kuzu` (GitNexus), `sqlite` (codebase-memory-mcp), else the backend's name | its state against the branch head: `OK` `current`, `STALE` `stale`, `NOT INDEXED` `missing`, `ERROR` `unknown`; the reason is `brain index`'s; a row read from the record of a backend this machine lacks is `unknown` (the index may live elsewhere), its record's state kept in the reason |
| `registry` | `property-multigraph` for a `kuzu` graph, else `other` | `import` | the read project's word (`kuzudb` read `kuzu`) | `unknown`, as pinned (« A read project's registries » below) |
| `lens` | `graph-of-graphs` (`graph_type: meta`), `code-property-graph` (`code`), else `other` | `view` | the read project's word | `unknown`, as pinned |
| `docgraph` | `link-graph` | `generated`, or `import` for a pinned copy | `json` | a document that names the commit it describes (`generated.ref`) against the head of its checkout (`current` only when it is the head; `stale`, with the number of commits behind, when it is an ancestor of the head; `unknown` when it is ahead of the head, on another branch or not in the checkout); a pinned copy as pinned (`unknown`: the read project's head is not read here); `unknown` with why otherwise |

Each entry carries the fields a peer graph atlas's entry holds (`id`, `name`, `family`, `backend`, `browsable`,
`viewer_url`, `freshness` with its reason, `criticality`, `role`, `source`), so two atlases meet entry by entry,
mapped and never renamed; `family` and `criticality` stay `null` until their vocabularies are mapped (a peer's
entries, read from its pinned registries, bring theirs). Then the atlas's own: `project`, `kind`,
`typology`, `speciality` (a list: a store's is the union of its layers'), `tool` (what reads or writes it:
`research_graph`, a code index backend, `docgraph`), `writer`, `readers`, `regenerate` (the command that rewrites
it, `null` for a source of truth), `nodes`, `edges`, `layers`, `topology` and `lens` (a lens's `meaning`,
`colour_by` and `scale`; `null` for a graph).

**Ids.** The hub's grammar (`<kind>:<namespace>/<local>`, atlas_version 1): `graph:<project>/<local>`, the local a
store's path relative to its project's root (`graph:lab/notes/graph`), `code-index/<repo>/<backend>`,
`docgraph/<name>`; a layer `<its store's id>#<layer>` (`#(no-layer)` for the nodes no layer holds). A store outside
its project's root (an overlay, a store declared by a full path) is `overlay/<n>` or `outside/<n>`, its rank among
the project's stores of that kind as declared (`graph:lab/overlay/1`, then `graph:lab/overlay/2`): built from no part
of its path, an id never holds a machine's folder (a home folder, an account's name), and two overlays at the usual
`notes/graph` of two repos never share one. Its `source` says where it is.

**A store's layers.** Each layer of the list with what its layer file says of itself (`typology`, `role`,
`speciality`; research_graph's README, « Graph templates »): a layer of the store's own takes `property-multigraph`,
`source` (or `generated`) and no speciality. An overlay's layers are `import`. The specialities (GA-3) group the
catalogue's layers by what they serve: development (work, features, code, docs_tests, delivery), decisions
(decisions, records, rules, lessons, settings), operations (operations, fleet), research (research, data), knowledge
(concept, tech, ideas).

**A store's topology, measured.** Per edge type, from the store's own files: `count`, `shape` — `chain` (each node
one edge in and one out at most, no cycle), `forest` (one edge out at most: one parent, no cycle), `dag` (no cycle),
`general` (a cycle) —, `bipartite` (no node type is both a source and a target: a separate flag, since a bipartite
graph is also a forest or a DAG), `acyclic`, `depth` (the longest path in edges; `null` with a cycle) and the node
types at each end (`from`, `to`: an end another store of the atlas holds has its type there; `?` only for an end no
store of the atlas holds, the ends `dangling` counts). Then the store's weak `components`, its
`largest_component`, its `isolated` nodes and its `dangling` edges (an end no store of the atlas holds: with
`--project`, an edge to another project's store counts there). The shape `lattice` is reserved for an order checked
as one (`wi-brain-fca-lattice`): never measured here.

**Freshness and its reason.** Never « unknown » without a reason: an unknown state says why (not in git, a pinned
copy, a commit this checkout lacks), so that « no stale graph » is never read where nothing was measured. A generated
layer is as last regenerated; its sources are not compared (a source changed in a way that changes none of its nodes
leaves the layer's files as they are, and a comparison would call it stale for good).

### The relations between graphs

`relations`: `{type, from, to, via, count}`, each between two entries' ids:

- `joins` a project's store and its overlay (`via` « overlays: read with the store »);
- `joins` a store's code layer and each code index `brain code-map` reads (`via` « brain code-map »);
- `joins` a store and another store whose nodes its edges name (`via` « cross-store edges », `count` the edges);
- `projects` a read project's registered graph and each of its lenses (`via` « the lens registry's source_path »);
- `derives` a read project's registered graph and the one its registry says is derived from it (`via` « the graph
  registry's freshness.derived_from_graph »).

The vocabulary also holds `imports`, `exports` and `realises`, produced by the entries that ship them (below).

### A read project's registries

A project the brain only reads (`access: read`) may keep its own atlas: a graph registry (a YAML mapping whose
`graphs` list holds one entry per graph: `id`, `name`, `path`, `backend`, `criticality`, `freshness`, …) and a lens
registry (a YAML mapping whose `lenses` list holds one entry per lens: `name`, `title`, `family`, `graph_type`,
`source_path`, `backend`, `color: {by, scale}`, `meaning`, …). `brain graphs pin` reads them at a commit, the
docgraph pin's pattern (`brain.atlaspin`; spec-brain-graph-atlas, GA-4):

```bash
brain graphs pin lab --from ~/clones/lab --ref v2.3 --graphs data/graph_registry.yaml --lenses data/lens_registry.yaml
brain graphs --atlas --all              # the read project's block now lists its graphs and lenses
```

- **The pin.** Each registry is read from the local clone with `git show <commit>:<path>` (never a checkout, never
  a write there), its shape checked (a mapping with its list; each entry a mapping with its `id`, or a lens's `name`,
  as text with no space, none twice; a blob past 4 MiB is refused before it is read, and a registry past 200,000
  values once its YAML aliases are copied is refused, so an alias bomb never fills the memory), and one machine-local
  copy written, `$BRAIN_HOME/atlas/<project>.json`
  (`{v: 1, project, pinned: {ref, at}, graphs: {file, doc} | null, lenses: {file, doc} | null}`), atomically: a
  refused pin (not a read project, no registry given, a ref the clone lacks, a file not there or of the wrong shape)
  exits 1 and keeps the copy already pinned. Pin again to move it to another commit: a pin replaces the whole copy,
  so a registry not given again is dropped (a note says so); delete the file to drop both.
  The registries stay the read project's: no graph of theirs is opened, only what the registry says of each.
- **The entries** (`brain graphs --atlas --all`, where the read projects are listed): a graph is
  `graph:<project>/registry/<id>`, kind `registry`, its `name`, `criticality` and `source` (its `path`) the
  registry's; a lens is `graph:<project>/lens/<name>`, kind `lens`, its `name` its `title` (else its name), its
  `family` the registry's, its `lens` key its `meaning` and colour dimension. A graph takes the `family` its lenses
  agree on (none when they disagree or no lens reads it). Both are `unknown` as pinned (the commit and the cadence
  the registry declares in the reason; the read project's head is not read here). A copy that cannot be read is one
  entry, `graph:<project>/registry`, `unreadable` with why.

### The atlas's keys (`atlas` 1)

A public contract, `graphs-atlas` in the contract registry (`brain.atlas.KEYS`): the `brain graphs --json` document
(`v` 1) unchanged, plus `atlas` (1), `relations` and each project's `graphs`. Keys are only added; a change of a
key's meaning, or of a vocabulary's word, is `atlas` 2. A reader shows a kind, typology, role, speciality, backend,
shape, state or relation it does not know as it is, and never refuses it; each vocabulary is closed with `other`.

```text
{v: 1, atlas: 1, scope, projects: [{...v 1's keys..., graphs: [
   {id, project, name, kind: store|overlay|code-index|docgraph|registry|lens, typology, role, speciality: [..], family, criticality,
    backend, tool, browsable, viewer_url, source, freshness: {state: current|stale|missing|unreadable|unknown, reason, commit, day},
    writer: [..], readers: [..], regenerate, nodes, edges,
    layers: [{id, name, catalogue, typology, role, speciality, mode, nodes, edges, freshness}],
    topology: {edge_types: {type: {count, shape: chain|forest|dag|general, bipartite, acyclic, depth,
                                   from: {type: n}, to: {type: n}}},
               components, largest_component, isolated, dangling} | null,
    lens: {meaning, colour_by, scale} | null}]}],
 relations: [{type: joins|derives|imports|exports|projects|realises, from, to, via, count}]}
```

## In the cockpit: the Graphs tab

`brain tui`'s Graphs tab (key `G`, after Features: PREM-6; `brain.graphtab`, `wi-brain-tui-graphs-tab`) shows this list
for the cockpit's scope: one project, or every project with `--all` (the projects the brain only reads come with their
pinned documentation graphs). It reads `brain graphs --json` (v 1) at each probe and after the project changes, as a
reader of this contract: a key it does not know is kept, a kind, mode or state it does not know is shown as it is.

```bash
brain tui --tab graphs              # the app, on the Graphs tab
brain tui --once --tab graphs --all # its text, once
```

One row per graph: each store's layer (`<store> · <layer>`), a store that cannot be read or is not there (its
error), each code index repo and backend, each documentation graph. Its columns: State, Project, Kind, Graph, Nodes,
Edges, Changed (the last commit's day, `*` for uncommitted changes) and Read by; Mode, Version and Why on `C`.

| State | Of | Colour |
|---|---|---|
| `current` | a layer whose files are committed | green |
| `unknown` | a layer outside git or never committed | dim |
| `missing` | a store not there, or a project not on this machine | dim |
| `unreadable` | a store or a documentation graph that does not read, or a store read in part (a file left out: its own row beside its layers) | red |
| `OK`, `STALE`, `NOT INDEXED`, `ERROR` | a code index, as `brain index` says it | green, yellow, yellow, red |
| `ok` | a documentation graph that reads (a pinned copy, or one that names no commit) | green |
| `current`, `stale` | a project's own documentation graph at its checkout's head, or behind it (read as the atlas does) | green, yellow |
| `stale` | a row whose freshness carries its own state (the atlas's words) | yellow |
| any other | as the registry says it | none |

`f` filters by kind and keeps the rows to look at (`state attention`: stale or an error); `s` sorts by project, state,
kind, nodes or last change. Enter opens a row's detail: its counts by node and edge type, its freshness, the commands
that write it (the layer file's own), the command that regenerates it (`brain sync`, `brain index REPO`, `brain
docgraph pin`), its query and impact entries, every reader, the catalogue's layers the store lacks and, for a
generated layer, the project's sources beside the graph. The list reads no layer's content; its query line does
(below), so `brain tui (Graphs, n)` is in every layer's `read_by`.

The tab's query line (PREM-8; `brain.tui_graphsearch`, its extension point `brain.graphtab.query_line`): `n` on the
Graphs tab, or Enter in the bar's search there, opens one input over a table of hits. Its words run `brain graphs
search` for the cockpit's scope (below), off the screen's thread; the hits fill a table in the cockpit's style (Score,
Project, Layer, Type, Id, Title), and the line under it says the selected hit's store, snippet and the command that
opens it. Escape closes it; `/` still filters the tab's rows.

## Searching the graphs

`brain graphs search` searches inside every graph layer of the scope's stores: each node's id, type, title and the
text of its props (their strings, those of their lists and mappings; never a number or a flag). `brain.graphsearch`,
`wi-brain-graphs-search`; spec decision premises §8.4 (PREM-8, option A).

```bash
brain graphs search graph atlas                  # the project at the current folder
brain graphs search atlas --all --layer decisions
brain graphs search zebra --project lab --json
```

- **Every word must match**, each as a prefix (`atl` finds `atlas`); the hits are ranked by `bm25` (SQLite FTS5), the
  id weighing most, then the title, then the type and the props. `--layer L` keeps one layer (`-` for the nodes no
  layer holds), `--limit N` the first N (20).
- **The text** groups the hits by layer, in the order of each group's best hit; each hit says its id, type, title,
  its snippet (the words found in brackets) and the command that opens it (`research_graph --store STORE item ID`:
  its props and its links both ways). With `--all` or several stores, each hit names its project and store.
- **One local index**, `<BRAIN_HOME>/cache/graphs-search/index-fts5.sqlite` (derived: deleting it costs one rebuild).
  A store's rows are replaced, in one transaction, only when its `schema.yaml` or a node file changed (their names,
  sizes and modification times: a node file deleted or added too), when its class changed, or when the index's own
  version, the engine's version or the layer catalogue did (a type moved to another layer); a call on unchanged
  stores reads the index as it is. A store gone from the disk (moved: its new path is indexed) loses its rows; an
  index that does not open is made again (an empty file written aside, then renamed).
- **One search at a time** reads and writes the index: its lock (`<BRAIN_HOME>/locks/graphs-search-<engine>.lock`,
  `brain.filelock`) is held from the index's opening to the last hit, across processes and the cockpit's threads, so
  the file is never replaced under a reader; it is written in WAL mode. A search that waits more than two minutes
  for another one stops and says so (exit 1); the cockpit's query line waits five seconds, then shows a « busy, try
  again » row (its quit is never held up).
- **The store classes** (SB-6): the index never leaves the machine. A `sealed` store (or stricter) is never indexed
  and its rows are dropped when it becomes so, even while outside the scope searched, then scrubbed from the file
  (`secure_delete`, FTS5's `optimize`, VACUUM: none of its words is left in the file's bytes); a store is classed for
  the project that reads it and for each project that owns it (an overlay takes its own project's class; when the
  registry cannot be read, its owner is unknown and the overlay is left out: « owner unknown »), two projects that
  share a store give it the strictest of their classes, and a store declared by a machine path in config.json
  (`$BRAIN_HOME/...`, `~/...`) takes that store's class; a scrub cut short (the process killed) runs again at the
  next search, a mark in the index saying it is pending; a `confidential` one is indexed but searched only with
  `--confidential`, as `brain notes find`; a store whose class cannot be read is left out (fail closed). Each store
  left out is named, with why.
- **Without FTS5** (an interpreter whose SQLite was built without it): the index is a plain table in its own file
  (`index-scan.sqlite`) and the search a plain scan, each word a substring of one field, case folded as Unicode
  folds it (FTS5 also ignores accents: `ete` finds `été` there, not in the scan), a simple score (the id, then the
  title, the type, the rest). It is said once per call, on stderr and in the JSON's `notice`.
- **Words** are runs of letters and digits, as FTS5 splits them: an underscore or a sign separates two words, and a
  query of signs alone is refused (exit 1).

Its `--json` keys are a public contract, the output contract `graphs-search` of `brain contracts` (`v` 1, keys only
added):

| Object | Keys |
|---|---|
| the document | `v`, `query` (its words; the question with `--meaning`), `scope` (`project` or `all`), `engine` (`fts5` or `scan`; with `--meaning`, `meaning` or `words`), `notice` (`""` when all ran), `hits`, `stores`, `skipped` |
| a hit | `id`, `type`, `layer` (null: no layer holds its type), `store` (its path from its project's root), `project`, `title`, `snippet`, `score` (larger is better: the negated bm25 under FTS5), `open` |
| a store searched | `project`, `store`, `class`, `nodes`, `rebuilt` (its rows were rebuilt by this call); only the stores searched: a confidential one without `--confidential` is under `skipped` |
| a store left out | `project`, `store`, `class` (null: no store there, or one of the personal sphere, not read), `why` |

A reader keeps a key it does not know, and shows an engine it does not know as it is.

## Searching by meaning

`brain graphs search --meaning` answers « do we already have something that does X? », « what did we decide about Y? »:
a question asked as a sentence, in French or in English, whatever the language of the texts. `brain.meaning`,
`wi-brain-feature-vectors`.

```bash
brain graphs meaning                    # what it needs on this machine: a plan, nothing written but the index's words
brain graphs meaning --apply            # fetch the model once, encode every passage
brain graphs search --meaning "a-t-on déjà de quoi sauvegarder les données ?"
brain graphs search --meaning "why no cloud vault?" --layer decisions --limit 10
```

- **The answer** is the nearest features, then specs, ADRs and DDRs: 5 of each kind (`--limit`), each with the passage
  that made it a hit and the command that opens it. `--layer`, `--project`, `--all`, `--confidential` and `--json` work
  as for the search by words, and so do the store classes: what that search leaves out, this one does too.
- **Two arms, fused** by reciprocal rank within each kind: any word of the question (a prefix each, accents folded, the
  words that say nothing left out, `bm25`), and the distance between the question and each passage, as vectors. A
  passage is some 45 words under the document's title: what the model reads whole (128 tokens), so every word of a
  document is in a vector. A document counts by its best passage.
- **What is read**: a feature's title and prose props; a spec's whole document; an ADR's own entry; for a DDR, what its
  node holds, never its record. A document is read through its node's anchor: a Markdown file inside the store's
  checkout, classed no stricter than the store. Its class is the strictest of its declared one (`classes.stores`,
  private without one: a public store reads public documents only) and of the class floor of each project whose folder
  holds it; a document of a project of the personal sphere is read only for a store of that sphere. Otherwise the
  node's own words stand alone.
- **The model** is paraphrase-multilingual-MiniLM-L12-v2 (Apache-2.0, 118 MB in 8-bit weights, 9 MB of tokenizer),
  pinned by revision and sha256, run on the processor. Only `brain graphs meaning --apply` uses the network, to fetch
  it from huggingface.co; nothing of yours is sent, and a search never fetches anything. onnxruntime, which runs the
  model, sends events and a device identifier to Microsoft by default (its own `docs/Privacy.md`): the brain turns
  that off before loading it (`ORT_DISABLE_TELEMETRY=1`, then its `disable_telemetry_events`). A model file damaged on
  the disk is fetched again by `--apply`. It needs the extra
  `meaning` (onnxruntime, tokenizers, numpy), locked by hash in `locks/meaning.txt`: `brain graphs meaning` prints the
  command that installs it, from the checkout's own lock or from its release's (an engine installed from a commit
  between two releases has none there: take the file of a clone). `brain update` keeps the extra. Never
  `pip install brain`: that name on PyPI is not this engine.
- **Without the extra or the model**, or when one does not load or run, the search still answers, by any word of the
  question; `engine` is then `words` and `notice` (on stderr in text) says what is missing.
- **The index** is `<BRAIN_HOME>/cache/graphs-search/index-meaning.sqlite`, the model in a folder beside it: derived,
  never in git, scrubbed like the other when a store turns sealed (a vector gives back part of its text, so it has its
  text's class). A document that turns stricter than its store leaves it the same way, at the next search of any
  project, by words or by meaning; a word taken out of a document leaves at the next search by meaning of its project. After a change the store's node
  files are read again, and of its documents those that changed: a node whose text did not change keeps its rows, a
  passage whose words did not its vector. A search encodes the new ones first, for 15
  seconds at most, and says how many are left; the first build is `--apply`'s.

**What it finds, measured** on 2027-01-02 with this code: 120 features, specs and ADRs drawn at random in a brain of
1,907 such documents, each asked in French and in English. The right one is among the first five of its kind 64 % of
the time in French (54 % by words alone, 95 % interval of the gain 2 to 19 points) and 78 % in English (68 %). On ADRs
asked in French the meaning adds little (58 % against 53 %, two questions of 40). Once the model is loaded (under a
second) a question takes some 35 ms; encoding runs at about 80 passages a second on four cores, and that brain has
37,000. The questions were written by an agent, not by the brain's owner.

## What it does not do yet

- The code half of the search (the code authority's own query, GitNexus's `query` or codebase-memory-mcp's
  `search_graph`, federated and never copied), the documentation graphs under `docgraph/`, the projects the brain only
  reads (searched through their own index once they publish one), the MCP twin of `brain graphs search` and the graph
  RAG (`brain context`, behind the same query line) are not built. Each one that ships adds itself to the `read_by` of
  the layers it reads, and the Graphs tab's Read by column shows it.
- A layer planned but not in the catalogue yet (a layer the owner's backlog plans) is not listed: the list says what
  the engine can add now.
- The atlas lists the graphs of the registry. The graph adapters' imports and exports (`$BRAIN_HOME/adapters/<id>/`,
  the relations `imports` and `exports`), the engine's derived views (the scope tree, the module map, the plan, the
  forecast: `derives`), the projections to GitNexus (`projects`) and the modules a project realises (`realises`)
  are entries and relations still to add. A read project's pinned registries are read on the machine that pinned
  them only (`$BRAIN_HOME`), and their freshness is not measured against the read project's head.
