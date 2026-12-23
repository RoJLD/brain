# Graph export: a store as one JSON-LD document, or one lens document

`brain graph export --format jsonld` (`brain.jsonld`, wi-brain-graph-export-jsonld) writes a graph store as one
JSON-LD 1.1 document, the format `brain-graph-jsonld` v 1 ([formats.md](formats.md#the-formats)). It is the first
slice of the graph adapters: research_graph's model is the pivot, and any RDF tool reads the document (Apache Jena,
rdflib, a triplestore, Neo4j through n10s). It needs the standard library only (the Lite tier): no RDF library, no
network, nothing fetched.

```text
brain graph export --format jsonld [--store S] [--select TERM...] [--hops N] [--out FILE] [--ceiling public|private]
brain graph export --format lens [--ttl-hours H] [the same options]
brain graph export --to ADAPTER [--ttl-hours H] [the same options]
```

`--format lens` writes the lens document a graph gateway serves ([« The lens document »](#the-lens-document)); `--to
ADAPTER` exports through a declared export adapter ([« Through an adapter »](#through-an-adapter)). The options
below, the class ceiling and the selection are the same for both formats.

- `--store S`: the graph store (default: the project's first store; `brain --store S graph export` too). `--project P`
  names the project, before or after the subcommand.
- `--select TERM`: the nodes to export, repeated or comma separated: an id, an alias of one (`props.aliases`, said on
  stderr), or `type:<Type>`. Default: every node of the store. A term that names nothing exits 1.
- `--hops N`: with `--select` only, the store's nodes up to N edges away too, either way (default 0). Another store's
  nodes are never added.
- `--out FILE`: the document written whole (a temporary file beside it, then a rename): a full disk or a killed run
  leaves the previous file as it was. Default: stdout.
- `--ceiling public|private`: the highest class of a store this export lets out (default `private`).

Exit 0 on a document, 1 on an error (no store, a store that does not load, a selection that names nothing, a file
that cannot be written), 2 on a store above the ceiling.

## The class ceiling

A store leaves only at or under the ceiling: `private` by default, `public` on demand, never `confidential`,
`sealed`, `resident`, `secret` or a tenant's store, whatever is asked (argparse refuses any other `--ceiling`). The
store's class is the strictest of:

- each file the load reads (`schema.yaml`, `edges.yaml`, `nodes/*.yaml`, `edges/*.yaml`): the class of the store of
  `config.json` `classes.stores` whose glob matches it first ([vault.md](vault.md)); a file no store classes, or one
  outside the brain's repo, is `private`. A file is also classed at its twins, the same file in the other checkouts
  of its repo, the strictest kept: in the main checkout for a file of a linked worktree (beside the checkout or
  inside it, `<repo>/.claude/worktrees/<name>`), in the config's worktree for a main checkout's file when
  `config.json` is read in a linked worktree. A twin in the brain's repo is classed by its globs and machine paths,
  a place no store declares counting as `private`; a twin outside it only by a machine path that holds it (`~/...`).
  A worktree's file never exports below the class of the same file in another checkout, nor below `private`;
- the project's floor along the scope tree (`projects.yaml` `classes: {floor}`, `scopes.yaml`).

A store of the **personal sphere** (the rule of `brain serve`, [serve.md](serve.md)) is refused as well, exit 2,
whatever its class. A node of it that another store's edges name is left out with those edges and the props that
hold its id, the count said on stderr. `--personal` writes both, in the owner's own terminal: it is refused in an
agent's session.

The stores whose nodes its edges name (another project's, brain.crossstore) are held to the same ceiling, since their
ids leave as references; from a linked worktree, those of the projects registered at its main checkout are the
worktree's (`brain.projects.seen_from`), except a store the worktree lacks and the main checkout holds untracked
(ignored, a repo of its own), read in the main checkout. Each is classed by the rule above (a store read in the main
checkout at its place there and at its twin in the config's worktree), and the personal sphere's ids left out are those
of both checkouts' stores (fail closed); a `--store` outside the root that no registered project lists is refused (its floor is
unknown: name its project with `--project`). A floor that cannot be read refuses the export (fail closed). The refusal names the class, the file or the scope that
sets it, and writes nothing.

## The document

```json
{
  "@context": {
    "@version": 1.1,
    "brain": "urn:brain:", "node": "urn:brain:node:", "prop": "urn:brain:prop:",
    "schema": "https://schema.org/", "skos": "http://www.w3.org/2004/02/skos/core#",
    "prov": "http://www.w3.org/ns/prov#",
    "title": "schema:name", "status": "brain:status", "level": "brain:level", "anchor": "brain:anchor",
    "repo": "brain:repo", "aliases": {"@id": "skos:altLabel", "@container": "@set"},
    "depends_on": {"@id": "brain:depends_on", "@type": "@id"},
    "produced_by": {"@id": "prov:wasGeneratedBy", "@type": "@id"}
  },
  "@graph": [
    {"@id": "_:export", "@type": "brain:GraphExport", "brain:format": "brain-graph-jsonld", "brain:v": 1,
     "brain:engine": "0.9.1", "brain:project": "brain", "brain:store": "notes/graph", "brain:class": "private",
     "brain:select": {"@value": [], "@type": "@json"}, "brain:hops": 0,
     "brain:nodes": 2, "brain:edges": 1, "brain:edge_props_left_out": 0},
    {"@id": "node:wi-export", "@type": ["brain:WorkItem"], "title": "Export the graph", "status": "todo",
     "aliases": ["wi-graph-export"], "prop:priority": "P2",
     "prop:links": {"@value": ["a", "b"], "@type": "@json"},
     "depends_on": ["node:wi-adapters"]},
    {"@id": "node:adr-2026-12-08-x", "@type": ["brain:ADR", "prov:Entity"], "title": "X", "status": "active",
     "anchor": "notes/decisions.md#2026-12-08-x"}
  ]
}
```

- **The context is in the document**, never fetched. The prefixes are local URNs, never a public address: `brain:`
  (the vocabulary: types, edge types, fields), `node:` (the ids), `prop:` (the props). Known vocabularies where they
  mean the same thing: a title is `schema:name`, `aliases` is `skos:altLabel`, an edge `produced_by` is
  `prov:wasGeneratedBy` (and `broader`, once a store holds the scope tree or tags, `skos:broader`). Each edge type the
  document holds is a term of the context (`@type: @id`). Everything else is fixed by the format's `v`.
- **A header first** in `@graph`, typed `brain:GraphExport`: the format and its `v` (a reader checks both first), the
  engine, project, store and class, the selection, and the counts.
- **Each node once**: `@id` `node:<id>` (the id percent-encoded where an IRI cannot hold a character as it is: a space,
  `#`, `%`), `@type` `brain:<Type>`, then a standard class where one fits (schema.org `CreativeWork` for `Spec`,
  `Doc`, `Paper`, `Runbook`; PROV-O `Entity` for `ADR`, `DDR`, `SDR`, `Verdict` and `Activity` for `Session`, `Action`,
  `Run`). Its fields under their names (a field with no value left out), `aliases` (a list of texts) beside them,
  then each other prop as `prop:<key>` (the key percent-encoded): a text, a number or a boolean as it is, any other
  value (a list, a mapping, null) an `@json` literal, so an RDF reading loses neither order nor shape. A YAML date is
  its ISO text.
- **Each edge a property of its source**, its values the targets' `node:` ids, sorted. Every edge of the store's files
  is kept, two of one node pair included (the loaded graph keeps one per pair). No reification: an edge's props are
  left out, counted (`brain:edge_props_left_out`) and said on stderr. A target may be outside the document (another
  store's node, or one `--select` left out): a reference, as in any RDF graph. An edge whose source is another store's
  node sits on an object of that `@id` alone, with no `@type`. An edge type that is not a plain term, or that names a
  field, `aliases` or a prefix, is written `brain:edge:<type>`.
- **Flat**, so every JSON-LD processor reads it alike: no `@nest`, no scoped context (rdflib 7 ignores a scoped
  context under `@nest`). pyld and rdflib read the same triples from a store of 7,255 nodes (81,327, 2026-12-08).
- **Deterministic**: the same store gives the same text (UTF-8, two spaces of indent, a final newline; nodes by id).

`brain.jsonld.read` turns a document back into the model: its header, `{id: node}` and the edges (the round trip the
tests check, on the frozen store of the last release). A document of another format, or of a higher `v`, is refused.

## What it does not do yet

- **Edge props** (the decision premises' `kind`, `holds`, `when`): left out, counted. A later `v` may carry them
  (JSON-LD-star's `@annotation` once it is a standard, or reification), as an addition.
- **Import**: the document is an export; a store is never written from one.
- **Other targets** (LadybugDB, Neo4j CSV): the later slices, each its own `--format` or `--to`, each declared in the
  tier registry as a graph adapter. A graph gateway reads the lens document (below).

## The lens document

`brain graph export --format lens` (`brain.lensgraph`, wi-brain-graph-export-a1) writes the store as one JSON document
in the shape a graph gateway serves to its viewers and agents, the one GitNexus' web view reads from `/api/graph`:
`{lens, nodes, relationships, meta}`, the format `brain-graph-lens` v 1. A gateway reads the file as one more lens,
as it is: it neither copies the store nor learns its YAML, and the store stays the truth.

```json
{
  "lens": {"name": "notes/graph", "backend": "brain", "schema_type": "domain"},
  "nodes": [
    {"id": "wi-export", "label": "CodeElement",
     "properties": {"name": "Export the graph", "domainType": "WorkItem", "community": "WorkItem",
                    "status": "todo", "priority": "P2", "links": "[\"a\", \"b\"]"}},
    {"id": "wi-parent", "label": "CodeElement",
     "properties": {"name": "A step of another store", "domainType": "WorkItem", "community": "WorkItem",
                    "status": "doing", "foreign": true, "store": "parent:notes/graph"}}
  ],
  "relationships": [
    {"id": "wi-export->wi-parent:depends_on", "sourceId": "wi-export", "targetId": "wi-parent",
     "type": "depends_on", "confidence": 1.0, "reason": "an edge of the store"}
  ],
  "meta": {
    "format": "brain-graph-lens", "v": 1, "engine": "0.10.1", "project": "brain", "store": "notes/graph",
    "class": "private", "select": [], "hops": 0, "node_count": 2, "edge_count": 1, "foreign_nodes": 1,
    "truncated": false, "edge_props_left_out": 0, "edges_outside": 0,
    "freshness": {"source": "content", "generated_at": "2026-12-10T14:00:00Z", "source_commit": "64b0f796",
                  "source_mtime": "2026-12-10T13:39:48Z", "uncommitted": false, "ttl_hours": 24,
                  "age_hours": 0.34, "stale": null,
                  "reason": "a snapshot: its age is now minus generated_at, read at read time; ..."}
  }
}
```

- **A node** `{id, label, properties}`: `id` the node's own id (the adapter's `key`; the target never gives one
  back), `label` `CodeElement` (the gateway's one node label: a viewer colours by `domainType`). `properties`:
  `name` (the title, else the id), `domainType` and `community` (the type), `filePath` (the anchor), `status`,
  `level`, `repo`, then each prop under its key: a text, a number or a boolean as it is, any other value (a list, a
  mapping) its JSON text, a date its ISO text. A prop named like one of these (or starting with `prop_`) is written
  `prop_<key>`. A field or prop with no value (null, an empty text) is left out, never an invented `""` a viewer would
  colour as a value.
- **Another store's node** an edge of the store names is a node too, `foreign: true` with its store's label (its
  type, title and status as that store gives them), so no relationship points at nothing. Its class is held to the
  same ceiling as the store's (« The class ceiling »).
- **A relationship** `{id, sourceId, targetId, type, confidence, reason}` per edge of the store's files: two of one
  pair are both kept, the second id numbered `#2`; `confidence` 1.0 (an edge of the store is a fact, not a guess).
  An edge's props are left out, counted (`meta.edge_props_left_out`, said on stderr). An edge of a selected node
  whose other end `--select` left out is left out too, counted (`meta.edges_outside`).
- **meta**: the format and its `v` (a reader checks both first), the engine, project, store and class, the
  selection, the counts, `truncated` false, and `freshness`.
- **Deterministic** but for `meta.freshness.generated_at` and `age_hours`: UTF-8, two spaces of indent, a final
  newline; nodes by id, relationships in the files' order.

### Its freshness

The store declares its own age in `meta.freshness`, so a gateway never reads it from the file's mtime (a copy, a
container image or a checkout gives the file a new mtime without changing its content):

- `source` `content`: the age is the document's, not the file's;
- `generated_at`: when the export ran (UTC, ISO 8601);
- `source_commit`, `source_mtime`: the last commit that touched the store's files and its time; null outside git;
- `uncommitted`: whether one of those files has changes no commit holds (then the content is newer than
  `source_mtime`);
- `ttl_hours`: the owner's declared refresh (`--ttl-hours`, else null);
- `age_hours`: the content's age when the file was written (`generated_at` minus `source_mtime`);
- `stale`: null. A snapshot's staleness is decided at read time (now minus `generated_at`, against `ttl_hours`),
  never frozen into the file as a green that turns false; `reason` says so.

`brain.lensgraph.read` turns a document back into its meta, the store's own nodes and the edges (the round trip the
tests check, on the frozen store of the last release). A document of another format, or of a higher `v`, is refused.

## Through an adapter

`brain graph export --to ADAPTER` exports through a declared export adapter (`tiers.yaml` `adapters`, the engine's:
`jsonld`, `lens`; `config.json` `knowledge.adapters`, the owner's; [tiers.md](tiers.md#graph-adapters)):

- its `format` picks the writer (`brain-graph-jsonld` v 1 or `brain-graph-lens` v 1); `--format`, if given, must
  agree;
- the ceiling is the stricter of `--ceiling` and its `class_ceiling` (never above `private`, whatever it declares);
- the file goes to `--out`, else, when its `state` is `adapters/<id>`, to
  `$BRAIN_HOME/adapters/<id>/<project>--<store>.<hash>.json` (`.jsonld` for JSON-LD): the store's label
  made a file name, then 8 hex digits of its hash when that changed it (`notes/graph` and `notes_graph` never share a
  file).

It exits 1, writing nothing, on an adapter no registry declares, a declaration `brain check` refuses, a direction
other than `export`, a `planned` adapter, a format this engine does not write, or `state: none` without `--out`.
An owner's declaration for a gateway on this machine:

```json
"knowledge": {"adapters": {"hub": {
  "genre": "graph", "title": "the Brain as one lens of a hub's graph gateway", "direction": "export",
  "exit": "machine", "source": "graph", "key": "id", "owns": [], "select": {}, "class_ceiling": "private",
  "state": "adapters/hub", "format": {"id": "brain-graph-lens", "v": 1},
  "command": "brain graph export --to hub --ttl-hours 24", "class": "extra", "profile": "custom",
  "provides": ["the hub's view of the Brain"], "requires": [], "resources": {},
  "fallback": "the hub shows no Brain lens; the store's own files stay the truth"}}}
```

## Its declaration

The export is the first graph adapter (wi-brain-graph-adapters): `tiers.yaml` declares it as `jsonld` (an export,
exit `machine`, ceiling `private`, the format `brain-graph-jsonld` v 1, profile lite, no requirement), checked by
`brain check` and reported by `brain health jsonld` ([tiers.md](tiers.md#graph-adapters)). A test holds the
declaration to the code: its ceiling is the export's highest, its format and `v` the module's. The lens document is
declared beside it as `lens` (the same keys, the format `brain-graph-lens` v 1), held to `brain.lensgraph` the same
way.
