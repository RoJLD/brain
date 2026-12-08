section: Added

- `brain graph export --format jsonld` (`wi-brain-graph-export-jsonld`, the first graph adapter slice): a graph store
  as one JSON-LD 1.1 document, the format `brain-graph-jsonld` v 1 (docs/graph-export.md, docs/formats.md), the
  standard library only. Its context is in the document, local (`brain:`, `node:`, `prop:` under `urn:brain:`, never a
  public address), with schema.org, SKOS and PROV-O where they mean the same thing (a title `schema:name`, `aliases`
  `skos:altLabel`, `produced_by` `prov:wasGeneratedBy`); each node once with its `@type`, fields and props, each edge
  a property of its source pointing at an `@id` (every edge of a node pair kept; an edge's props left out, counted).
  `--select` takes ids, aliases or `type:T`, `--hops N` the neighbours; `--out` writes the file whole. A store above
  the class ceiling (`private` by default, `public` on demand; never confidential, sealed or secret) is refused,
  exit 2.
