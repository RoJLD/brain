section: Added

- `brain graph export --format lens` (`brain.lensgraph`, docs/graph-export.md « The lens document »): a graph store as
  one lens document, the format `brain-graph-lens` v 1, `{lens, nodes, relationships, meta}`, the shape a graph
  gateway serves to its viewers and agents (GitNexus' web view reads it). Another store's node an edge names is a
  `foreign` node, so no relationship points at nothing; `meta.freshness` is the store's own declaration of its age
  (its last commit, uncommitted changes, the export's time, `--ttl-hours`), never a file's mtime, and `stale` is
  left to the reader. Declared as the engine's `lens` export adapter beside `jsonld`.
- `brain graph export --to ADAPTER`: an export through a declared export adapter (`tiers.yaml`, or the owner's
  `config.json` `knowledge.adapters`): its format picks the writer, its class ceiling caps `--ceiling`, and with
  `state: adapters/<id>` the file goes to `$BRAIN_HOME/adapters/<id>/<project>--<store>.<hash>.json` (two labels
  never share a file). An undeclared, refused, planned or non-export adapter, or an unknown format, exits 1 and
  writes nothing.
