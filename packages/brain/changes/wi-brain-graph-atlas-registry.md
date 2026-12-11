section: Added

- `brain graphs --atlas [--project P | --all] [--json]`: the graph atlas (`brain.atlas`, docs/graphs.md « The atlas »,
  `wi-brain-graph-atlas-registry`). One entry per graph of the registry (a store, an overlay, a code index, a
  documentation graph), id `graph:<project>/<local>` in the hub's grammar, with a peer atlas's entry fields and its
  typology, role, specialities, backend, freshness with its reason, writer, readers and the command that regenerates
  it; a store's layers with what their layer files say of themselves; per edge type its measured shape (chain,
  forest, DAG, general), whether it is bipartite and its depth, and the store's components, isolated nodes and
  dangling edges; the relations between graphs (`joins`: overlays, the code layer and the code index `brain code-map`
  reads, cross-store edges, counted). The JSON is `brain graphs --json` v 1 unchanged plus the additive keys `atlas`
  (1), `relations` and each project's `graphs`, locked as the output contract `graphs-atlas`. It writes nothing.
