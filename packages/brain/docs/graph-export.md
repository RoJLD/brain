# Graph export: a store as one JSON-LD document

`brain graph export --format jsonld` (`brain.jsonld`, wi-brain-graph-export-jsonld) writes a graph store as one
JSON-LD 1.1 document, the format `brain-graph-jsonld` v 1 ([formats.md](formats.md#the-formats)). It is the first
slice of the graph adapters: research_graph's model is the pivot, and any RDF tool reads the document (Apache Jena,
rdflib, a triplestore, Neo4j through n10s). It needs the standard library only (the Lite tier): no RDF library, no
network, nothing fetched.

```text
brain graph export --format jsonld [--store S] [--select TERM...] [--hops N] [--out FILE] [--ceiling public|private]
```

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
  outside the brain's repo, is `private`;
- the project's floor along the scope tree (`projects.yaml` `classes: {floor}`, `scopes.yaml`).

The stores whose nodes its edges name (another project's, brain.crossstore) are held to the same ceiling, since their
ids leave as references; a `--store` outside the root that no registered project lists is refused (its floor is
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
- **Other targets** (LadybugDB, Neo4j CSV, the A1 gateway): the later slices, each its own `--format` or `--to`,
  each declared in the tier registry as a graph adapter.

## Its declaration

The export is the first graph adapter (wi-brain-graph-adapters): `tiers.yaml` declares it as `jsonld` (an export,
exit `machine`, ceiling `private`, the format `brain-graph-jsonld` v 1, profile lite, no requirement), checked by
`brain check` and reported by `brain health jsonld` ([tiers.md](tiers.md#graph-adapters)). A test holds the
declaration to the code: its ceiling is the export's highest, its format and `v` the module's.
