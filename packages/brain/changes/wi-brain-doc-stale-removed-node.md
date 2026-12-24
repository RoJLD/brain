section: Fixes

- `doc.stale` keeps naming a node removed from the store's hand files after a `brain sync`, as long as the doc still
  names its id and no other store of the registry holds it: the sync dropped the citation, and the warning with it. A
  node that only moves from a generated file to a hand file no longer makes the docs that cite it stale, nor the scout
  list them as `doc.reread` (`wi-brain-doc-stale-removed-node`).
