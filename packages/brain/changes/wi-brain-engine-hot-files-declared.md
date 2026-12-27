section: Changes

- The lists that every new format, contract or guarded command wrote in are taken apart, so that two pull requests on
  different parts of the engine no longer meet on them: the public contracts are declared by part in `brain.declared`,
  a schema is registered by its file alone, a format says its place in the upgrade test beside its fixtures, and
  `guard.sh`'s word lists hold one subject per line. No format, contract or guard changes; `brain contracts` lists
  the same contracts, grouped by part (`wi-brain-engine-hot-files`).
