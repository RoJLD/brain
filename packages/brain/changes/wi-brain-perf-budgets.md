section: Changes

- `brain queue` opens what changed since the last run instead of everything, with the same output
  (`wi-brain-perf-budgets`). A store's nodes and edges, and the stores its edges reach, are read from one snapshot of
  the read index each; a transcript found without a denied call is not opened again while its size and time stay the
  same (`<BRAIN_HOME>/cache/denials.json`: no text, safe to delete); the desktop app's session files are parsed only
  when they change. On a loaded Windows machine: 112, 90 and 23 s before, 8.3, 6.1 and 8.6 s after. `brain usage --by`
  reads the store from the same snapshot. The first run after a store changed still reads all of it
  (docs/performance.md).
