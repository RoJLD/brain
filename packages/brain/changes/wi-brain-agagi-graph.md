section: Added

- `brain graph import ADAPTER` (`brain.mdrecords`, docs/graph-import.md): the first import adapter's format,
  `md-records` v 1. An adapter declared with `direction: import` reads a folder of Markdown records (a YAML front
  matter with an id and typed links: `select` `dirs`, `links`, `resolve` for a scalar key that names another record,
  `names` for an id taken from a file name) into a generated research_graph store of its own,
  `$BRAIN_HOME/adapters/<id>/graph` (or `--out`), replaced whole at each run. The source is only read; `import.json`
  records its commit and what was left out (no id, a front matter that does not parse, a duplicate id, a link to an
  absent record, a second key between two records). The store is loaded before it takes the previous one's place: a
  run cut midway leaves the previous store; a folder the importer did not write is never replaced.
