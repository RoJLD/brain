section: Changes

- The YAML memo (`research_graph.yamlio`) holds 8,192 files instead of 1,024: a store whose work nodes live in their own
  files (`wi-brain-graph-file-per-item`) has one file per item and per item's edges, 2,317 in a real store, which
  thrashed the old cap (4.7 s a re-read instead of 0.5 s).
