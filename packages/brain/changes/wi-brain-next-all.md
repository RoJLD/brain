section: Added

- `brain next --all` and `brain next --scope REF [--top N] [--explain] [--json]`: every project of the registry (or of
  a node of the scope tree) in one table, with its open wave, its open items startable, doing, blocked, waiting on the
  owner or claimed, and its next ones; then the open items of all of them in four groups: small with a large effect,
  medium with a large effect, large ones, everything else (`brain.backlog`, docs/next-all.md, `wi-brain-next-all`). A
  large effect is a P0 or a P1, or a P2 that frees 5 open items or more, directly or through others. A project whose
  items live in another store counts those and says where, a read-only one says so, what waits on the owner is marked.
  `--json` is the output contract `next-all` (`next-all/v1`).
- The queue, the cockpit, `brain status` and the waves read what an item waits on and what it frees from one place
  (`brain.chain`); their output is unchanged.
