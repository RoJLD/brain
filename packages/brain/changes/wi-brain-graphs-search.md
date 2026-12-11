section: Added

- `brain graphs search WORDS [--layer L] [--project P | --all] [--confidential] [--limit N] [--json]` searches
  inside every graph layer of the scope's stores: each node's id, type, title and props' text, every word a prefix,
  ranked by bm25 (`brain.graphsearch`, docs/graphs.md « Searching the graphs », `wi-brain-graphs-search`). One local
  SQLite FTS5 index under `<BRAIN_HOME>/cache/graphs-search/`, a store's rows rebuilt only when its files changed; a
  sealed store is never indexed, a confidential one searched only with `--confidential`; where the interpreter's
  SQLite lacks FTS5, a plain scan, said once. The hits are grouped by layer, each with the command that opens it;
  `--json` is the output contract `graphs-search` (v 1). The cockpit's Graphs tab opens it as its query line (`n`, or
  Enter in the bar's search there): one input over a table of hits. Every layer's `read_by` in `brain graphs --json`
  now names `brain graphs search` and `brain tui (Graphs, n)`.
