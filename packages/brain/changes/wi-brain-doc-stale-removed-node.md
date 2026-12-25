section: Fixes

- After a `brain sync`, `brain check` still warns (`doc.stale`) of a doc that names a node removed from the store's hand
  files, until the doc is re-read, unless another store of the registry holds the node: the sync dropped the citation,
  and the warning with it. The view `docs_graph.md` does not change. A node that only moves from a generated file to a
  hand file no longer makes the docs that cite it stale, nor the scout list them as `doc.reread`
  (`wi-brain-doc-stale-removed-node`).
