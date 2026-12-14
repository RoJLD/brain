section: Added

- `research_graph.snapshots`: what a read builds from a store, kept across processes within `disk_index(DIR,
  allow)`, valid while its sources' stamp (each folder's names, sizes and modification times, by one `os.scandir`) is
  unchanged: `load_store` with the store's own schema reads its graph from one file instead of every node and edge
  file (one file per item or a few large ones alike). A source younger than 2 s is never snapshotted; a result whose
  sources changed while it was built is not written; a snapshot is read back by the YAML cache's restricted
  unpickler (a graph kept as its plain maps), and only for sources `allow` accepts: a refused one keeps the result in
  memory and removes its old snapshot. `RESEARCH_GRAPH_YAML_CACHE=0` turns it off (`wi-brain-perf-budgets`).
