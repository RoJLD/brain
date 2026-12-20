section: Fixes

- `brain graphs search` and `brain graph export` (JSON-LD and lens) work out a store's class with each declared machine
  path resolved once per store instead of once per file: on a store of 3,800 files, minutes become seconds
  (`wi-brain-graphs-search-class-cost`).
