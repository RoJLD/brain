section: Added

- `brain next --all` and `brain next --scope REF [--top N] [--explain] [--json]`: every project of the registry (or of
  a node of the scope tree) in one table, with its open wave, its open items startable, doing, blocked, waiting on the
  owner or claimed, and its next ones; then the open items of all of them in one order: the owner's priority, then
  what each one frees in every store, directly or through others (5 open items or more, 1 to 4, none), then its size,
  the smaller first (`brain.backlog`, docs/next-all.md, `wi-brain-next-all`). A project whose items live in another
  store counts those and says where, a read-only one says so, what waits on the owner is marked. `--json` is the output
  contract `next-all` (`next-all/v1`).
- The queue, the cockpit, `brain status` and the waves read what an item waits on and what it frees from one place
  (`brain.chain`); their output is unchanged.
