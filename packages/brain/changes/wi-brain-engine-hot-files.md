section: Changes

- The contracts lock and the doc lists no longer conflict between PRs (`wi-brain-engine-hot-files`, LC-1). The
  contracts lock is the folder
  `src/brain/contracts.lock/` (lock v2): one file per contract, the CLI's surface one file per command, no digest
  stored (a schema's computed from its file, a surface's from itself); `brain contracts --write` writes it and removes
  the old `contracts.lock.json`, which `brain contracts check` still reads at a base before the move (the move judges
  no contract changed). A `_lock.json` of a newer layout is refused, never guessed. The README's read commands and
  docs/formats.md's formats table are assembled from `docs/fragments/<list>/`, one file per entry, by the new
  `brain doc-fragments [--write]` (`doc-fragments/v1`, docs/formats.md « Doc fragments »), and the suite fails on a
  region left stale. Over the PRs of 2026-11-26 to 2026-12-11, the pairs of open PRs that both moved the lock went
  from 59 conflicting of 59 to 1.
